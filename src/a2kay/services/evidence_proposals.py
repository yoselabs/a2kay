"""Open statements + proposed evidence links (evidence-verification D1).

The substrate under reactive verification. Two concerns, one module because they are
one question — *what is still unproven, and what might prove it*:

* :func:`EvidenceProposalStore.open_statements` — statement nodes with no ``evidence``
  edge bound to an entity whose ``strength`` is above ``asserted``, i.e. nothing backs
  them. Only these are matching candidates: the strongest evidence decides how well a
  claim is backed, so more evidence for a backed claim would change nothing.
* the ``evidence_proposal`` table — a match awaiting a human.

Two properties of the table are load-bearing and easy to break by analogy with its
neighbours:

1. **It is not derived, and reindex must not sweep it.** Every other table in the graph
   sidecar is rebuildable from files; this one holds a dismissal, which is a human
   decision with no on-disk source. Dropping it on re-scan would resurrect every
   rejected match forever.
2. **Reads join to ``node``, so orphans disappear.** A statement's uri is a hash of its
   ``id``, else its ``content``, so editing the content of a statement without an ``id``
   *is* an identity change. Joining on read is what
   retires proposals against the statement that no longer exists — no migration, no
   sweep, no orphan rows to reason about.

Lives beside ``graph_store`` rather than inside it: that module is already over the
AK014 500-SLOC budget, and this is a self-contained concern with its own table — the
same split ``graph_store_schema`` took.

This is the one module (with the matcher) that names the claim ontology's words — the
``statement`` kind, its ``evidence`` field, the ``strength`` field of what it links to.
The engine does not (ADR 0038); this feature moves to a pack job once a job can reach
search and a queue.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import duckdb

PENDING = "pending"
DISMISSED = "dismissed"

#: The kernel pack's claim kind (ADR 0038: the pack's word, not the engine's).
STATEMENT_KIND = "statement"

# A statement node `n` is open when none of its `evidence` edges is bound to an entity
# whose `strength` is above `asserted` — the pack's evidence field and its weakest tier.
# One predicate, so the candidate list and the queue agree.
_OPEN = """
    n.type = ? AND n.derived_from IS NOT NULL
    AND NOT EXISTS (
        SELECT 1 FROM edge e
        JOIN node_prop p ON p.node_uri = e.target_uri AND p.key = 'strength' AND p.value <> 'asserted'
        WHERE e.source_uri = n.uri AND e.edge_type = 'evidence' AND e.target_uri IS NOT NULL
    )
"""


@dataclass(frozen=True)
class OpenStatement:
    """A reified statement with no resolved evidence — a matching candidate."""

    uri: str
    content: str
    subject_uri: str


@dataclass(frozen=True)
class EvidenceProposal:
    """A proposed (statement, evidence) link awaiting a human.

    ``reason`` names which pass matched and why, so the queue is reviewable without
    re-deriving the match. ``statement_content``/``subject_uri`` are joined in on read
    for display; they are not stored on the row.
    """

    statement_uri: str
    evidence_uri: str
    score: float
    reason: str
    status: str
    created_at: str
    statement_content: str = ""
    subject_uri: str = ""


class EvidenceProposalStore:
    """Read/write API over ``evidence_proposal`` plus the open-statement query.

    Constructed by the composition root from the graph sidecar's shared connection (``GraphStore.connection``);
    owns no connection lifecycle of its own.
    """

    def __init__(self, conn: duckdb.DuckDBPyConnection) -> None:
        self._conn = conn

    # --- candidates ---------------------------------------------------------

    def open_statements(self) -> list[OpenStatement]:
        """Every statement nothing backs yet (see ``_OPEN``).

        A statement node carries its ``content`` as ``title`` and its subject as
        ``derived_from`` (set by the indexer at reification), so this needs no second
        lookup. Ordered by uri for a stable sweep.
        """
        rows = self._conn.execute(
            f"""
            SELECT n.uri, n.title, n.derived_from
            FROM node n
            WHERE {_OPEN}
            ORDER BY n.uri
            """,  # noqa: S608 -- `_OPEN` is a module constant; values are `?` binds
            [STATEMENT_KIND],
        ).fetchall()
        return [OpenStatement(uri=r[0], content=r[1] or "", subject_uri=r[2]) for r in rows]

    # --- proposals ----------------------------------------------------------

    def propose(self, *, statement_uri: str, evidence_uri: str, score: float, reason: str, created_at: str) -> bool:
        """Record a proposed evidence link; return whether a new row was written.

        Idempotent on ``(statement_uri, evidence_uri)`` and **never resurrects a
        dismissal** — re-proposing a pair the user rejected is a no-op, which is the
        whole point of persisting ``dismissed``. An existing pending row is left as it
        is rather than re-scored, so a repeated sweep does not churn the queue.
        """
        existing = self._conn.execute(
            "SELECT status FROM evidence_proposal WHERE statement_uri = ? AND evidence_uri = ?",
            [statement_uri, evidence_uri],
        ).fetchone()
        if existing is not None:
            return False
        self._conn.execute(
            """
            INSERT INTO evidence_proposal (statement_uri, evidence_uri, score, reason, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            [statement_uri, evidence_uri, float(score), reason, PENDING, created_at],
        )
        return True

    def pending(self, *, limit: int | None = None) -> list[EvidenceProposal]:
        """Pending proposals, strongest first, joined to their statement node.

        Two joins do all the retiring, so nothing ever has to be swept:

        * to ``node`` — a proposal whose statement no longer exists (its ``content``
          was edited, so its hash-derived uri changed) does not come back;
        * to the open predicate — a proposal against a statement that is no longer
          open does not come back either. That is what makes *accepting* a proposal
          an ordinary ``entity.update``: appending the evidence ref binds a backing
          edge at the next index, and the queue drains itself. Note it drains for
          *any* accepted evidence, not only the proposed one — the strongest evidence
          wins, so a second proposal would change nothing about the statement.
        """
        sql = f"""
            SELECT ep.statement_uri, ep.evidence_uri, ep.score, ep.reason, ep.status, ep.created_at,
                   n.title, n.derived_from
            FROM evidence_proposal ep
            JOIN node n ON n.uri = ep.statement_uri
            WHERE ep.status = ? AND {_OPEN}
            ORDER BY ep.score DESC, ep.statement_uri, ep.evidence_uri
        """  # noqa: S608 -- `_OPEN` is a module constant; values are `?` binds
        params: list[object] = [PENDING, STATEMENT_KIND]
        if limit is not None:
            sql += " LIMIT ?"
            params.append(limit)
        return [
            EvidenceProposal(
                statement_uri=r[0],
                evidence_uri=r[1],
                score=float(r[2]),
                reason=r[3],
                status=r[4],
                created_at=r[5],
                statement_content=r[6] or "",
                subject_uri=r[7] or "",
            )
            for r in self._conn.execute(sql, params).fetchall()
        ]

    def pending_count(self) -> int:
        """Size of the queue :meth:`pending` returns — same joins, so they agree."""
        row = self._conn.execute(
            f"""
            SELECT count(*) FROM evidence_proposal ep
            JOIN node n ON n.uri = ep.statement_uri
            WHERE ep.status = ? AND {_OPEN}
            """,  # noqa: S608 -- `_OPEN` is a module constant; values are `?` binds
            [PENDING, STATEMENT_KIND],
        ).fetchone()
        return int(row[0]) if row else 0

    def dismiss(self, *, statement_uri: str, evidence_uri: str) -> bool:
        """Mark a proposal dismissed; return whether a row changed.

        Durable by design: the row stays so :meth:`propose` can refuse to re-offer it.
        """
        before = self._conn.execute(
            "SELECT status FROM evidence_proposal WHERE statement_uri = ? AND evidence_uri = ?",
            [statement_uri, evidence_uri],
        ).fetchone()
        if before is None or before[0] == DISMISSED:
            return False
        self._conn.execute(
            "UPDATE evidence_proposal SET status = ? WHERE statement_uri = ? AND evidence_uri = ?",
            [DISMISSED, statement_uri, evidence_uri],
        )
        return True

    def proposed_evidence_for(self, evidence_uri: str) -> set[str]:
        """Statement uris already proposed (in any status) against this evidence."""
        rows = self._conn.execute(
            "SELECT statement_uri FROM evidence_proposal WHERE evidence_uri = ?",
            [evidence_uri],
        ).fetchall()
        return {r[0] for r in rows}


__all__ = ["DISMISSED", "PENDING", "STATEMENT_KIND", "EvidenceProposal", "EvidenceProposalStore", "OpenStatement"]
