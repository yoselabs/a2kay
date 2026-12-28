from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.sensitivity import PRIVATE
from a2kay.core.uri import resolution_key
from a2kay.services.addressing import ref_of
from a2kay.services.graph.leg import GraphLeg
from a2kay.services.graph.leg import rank as graph_leg_rank
from a2kay.services.search.retrieval.plan import ref_to_uri
from a2kay.services.search.retrieval.rank import ENTITY_PREFIX, UNSEARCHED, Match, Ranked
from a2kay.services.suggest import closest
from a2kay.wire.models import NameGuess, SearchHit

if TYPE_CHECKING:
    from collections.abc import Collection, Mapping, Sequence

    from a2kay.core.schema import EntityType
    from a2kay.core.sensitivity import Visibility
    from a2kay.services.graph.store import GraphReads
    from a2kay.services.search.index import SearchStore
    from a2kay.services.search.query import Hit, Results, Tiers
    from a2kay.services.search.retrieval.plan import Scope
    from a2kay.wire.models import SearchMode

_PEOPLE_KINDS = frozenset({"person", "org"})
_PEOPLE_BONUS = 0.5
_NAMED_WITHHELD = 5
_RELATED_POOL = 50
_TEXT_LEG = 20
_PREFIX_MIN = 3


class TextRanker:
    def __init__(self, graph: GraphReads, search: SearchStore | None) -> None:
        self._graph = graph
        self._search = search

    def word_counts(self, text: str, allowed: set[str] | None, visibility: Visibility) -> dict[str, int]:
        from a2kay.services.search.match import parse  # noqa: PLC0415

        assert self._search is not None  # noqa: S101
        out: dict[str, int] = {}
        for word in self._search.constraining(parse(text).words):
            found = self._search.matches([word], [], visibility=visibility)
            owners = self.owners([m.key for m in found], visibility)
            holders = {o[0] for o in owners.values() if allowed is None or o[0] in allowed}
            out[word] = len(holders)
        return out

    def names_near(self, text: str, visibility: Visibility) -> list[NameGuess]:
        labels: dict[str, str] = {}
        for node in self._graph.all_nodes(visibility=visibility):
            if node.derived_from is not None or node.type in UNSEARCHED:
                continue
            for i, name in enumerate(filter(None, (node.title or node.id, *node.aliases))):
                labels[f"{node.uri}\x00{i}"] = name
        out: dict[str, NameGuess] = {}
        for key, _score in closest(text, labels):
            uri = key.split("\x00", 1)[0]
            out.setdefault(uri, NameGuess(ref=ref_of(uri), name=labels[key]))
        return list(out.values())

    def exact(self, text: str, scope: Scope, vector: list[float] | None) -> tuple[Ranked, set[str] | None, Tiers]:
        from a2kay.services.search import query as tiered  # noqa: PLC0415

        assert self._search is not None  # noqa: S101
        vis = scope.visibility
        wide = vis if vis.admits("private") else PRIVATE
        allowed = scope.counting(wide).matching(self._graph) if scope.narrows() else None
        found = tiered.tiers(self._search, text, visibility=wide)
        as_ref = resolution_key(text).lower()
        names = [
            (n, (3.0 if n.anchor.lower() == as_ref else 2.0) + (_PEOPLE_BONUS if n.type in _PEOPLE_KINDS else 0.0))
            for n in self._graph.nodes_named(text, visibility=wide)
            if n.derived_from is None and n.type not in UNSEARCHED
        ]
        if len(text) >= _PREFIX_MIN:
            names += [(n, 1.0) for n in self._graph.nodes_prefixed(text, visibility=wide, limit=None) if n.type not in UNSEARCHED]
        owners = self.owners([m.key for m in found.text], wide)
        withheld: set[str] = set()
        matches: dict[str, Match] = {}
        for node, score in names:
            if allowed is not None and node.uri not in allowed:
                continue
            if not vis.admits(node.sensitivity_eff):
                withheld.add(node.uri)
            elif node.uri not in matches:
                matches[node.uri] = Match(node.uri, "name", score, (node.title or node.id).casefold())
        ranked = []
        for m in found.text:
            owner = owners.get(m.key)
            if owner is None or (allowed is not None and owner[0] not in allowed):
                continue
            if not vis.admits(owner[1]):
                withheld.add(owner[0])
            else:
                ranked.append(m)
        for m in tiered.fuse_text(self._search, ranked, vector, visibility=vis):
            uri = owners[m.key][0]
            if uri not in matches:
                matches[uri] = Match(uri, "text", m.score, "", m.top or (m.best_cid,), m.hits)
        offered = {
            n.uri: (ref_of(n.uri), n.title or n.id)
            for n, _ in names
            if n.uri in withheld and n.uri not in matches and n.sensitivity_eff == PRIVATE.ceiling
        }
        hidden = withheld - set(matches) - set(offered)
        ranked_names = Ranked.of(
            matches.values(),
            withheld=len(hidden),
            kinds=(ref_of(uri).split("/", 1)[0] for uri in hidden),
            named=list(offered.values())[:_NAMED_WITHHELD],
        )
        return ranked_names, allowed, found

    def partial(self, text: str, allowed: set[str] | None, visibility: Visibility) -> tuple[Match, ...]:
        from a2kay.services.search import fuzzy  # noqa: PLC0415
        from a2kay.services.search.match import parse  # noqa: PLC0415

        assert self._search is not None  # noqa: S101
        parsed = parse(text)
        found = self._search.partial_matches(parsed.words, parsed.exact, visibility=visibility)
        owners = self.owners([m.key for m, _ in found], visibility)
        out: dict[str, Match] = {}
        for m, missing in found:
            owner = owners.get(m.key)
            if owner is None or (allowed is not None and owner[0] not in allowed) or owner[0] in out:
                continue
            out[owner[0]] = Match(owner[0], "partial", m.score, cids=m.top or (m.best_cid,), hits=m.hits, missing=missing)
            if len(out) >= fuzzy.SETTINGS.rerank_depth:
                break
        return tuple(out.values())

    def head(
        self,
        text: str,
        phrasings: Sequence[str],
        vectors: Sequence[list[float] | None],
        schemas: Mapping[str, EntityType],
        *,
        base: Ranked,
        allowed: set[str] | None,
        visibility: Visibility,
    ) -> tuple[Match, ...]:
        from a2kay.services.search import fuzzy, stages  # noqa: PLC0415

        assert self._search is not None  # noqa: S101
        store = self._search
        with stages.stage("graph"):
            leg = (
                graph_leg_rank(self._graph, text, schemas.keys(), unsearched=UNSEARCHED, visibility=visibility)
                if fuzzy.SETTINGS.graph > 0
                else GraphLeg()
            )
        texts = [m for m in base.matches if m.tier == "text"]
        with stages.stage("fts"):
            every_word = [cid for cid, _ in store.lex_all(text, fuzzy.POOL, visibility=visibility, within=allowed)]
        own = [m.cids[0] for m in texts[:_TEXT_LEG] if m.cids]
        found = fuzzy.candidates(
            store,
            [text, *phrasings],
            vectors,
            graph=leg.ranked,
            extra=[(every_word, 2.0), (own, 1.0)],
            n=_RELATED_POOL + len(base.matches),
            visibility=visibility,
            within=allowed,
        )
        pool = fuzzy.rerank(store, text, found, leg.answers)
        owners = self.owners([r.key for r in pool], visibility)
        taken = base.by_uri()
        out: dict[str, Match] = {}
        for r in pool:
            found_owner = owners.get(r.key)
            owner = found_owner[0] if found_owner is not None else None
            if owner is None or (allowed is not None and owner not in allowed) or owner in out:
                continue
            exact = taken.get(owner)
            if exact is not None and exact.tier == "name":
                continue
            out[owner] = exact if exact is not None else Match(owner, "related", cids=r.cids, weak=r.weak)
            if len(out) >= fuzzy.SETTINGS.rerank_depth:
                break
        return tuple(out.values())

    def restore_head(
        self,
        refs: Sequence[str],
        base: Ranked,
        vector: list[float] | None,
        allowed: set[str] | None,
        visibility: Visibility,
        *,
        weak: frozenset[str] = frozenset(),
    ) -> tuple[Match, ...]:
        assert self._search is not None  # noqa: S101
        uris = [u for u in (ref_to_uri(r) for r in refs) if u is not None and (allowed is None or u in allowed)]
        visible = {n.uri for n in self._graph.nodes_at_uris(uris, visibility=visibility)}
        taken = base.by_uri()
        loose = [u for u in uris if u in visible and u not in taken]
        best = self._search.best_by_key(vector, loose, visibility=visibility)
        out: list[Match] = []
        for uri in uris:
            exact = taken.get(uri)
            if exact is not None and exact.tier != "name":
                out.append(exact)
            elif exact is None and uri in visible:
                out.append(Match(uri, "related", cids=(best[uri],) if uri in best else (), weak=ref_of(uri) in weak))
        return tuple(out)

    def owners(self, keys: Sequence[str], visibility: Visibility) -> dict[str, tuple[str, int]]:
        uris = [k for k in keys if k.startswith(ENTITY_PREFIX)]
        return {n.uri: (n.derived_from or n.uri, n.sensitivity_eff) for n in self._graph.nodes_at_uris(uris, visibility=visibility)}

    def search(
        self,
        query: str,
        limit: int = 8,
        *,
        kinds: Collection[str] | None = None,
        mode: SearchMode = "hybrid",
        query_vector: list[float] | None = None,
        visibility: Visibility,
    ) -> Results:
        from a2kay.services.search import search as run_search  # noqa: PLC0415

        if self._search is None:
            msg = "search is not configured for this instance"
            raise RuntimeError(msg)
        named = self._named(query, kinds, visibility) if mode == "hybrid" else []
        return run_search(
            self._search,
            query,
            limit,
            kinds=kinds,
            mode=mode,
            named=named,
            query_vector=query_vector,
            entities=lambda keys: self.owners(keys, visibility).keys(),
            visibility=visibility,
        )

    def hits(self, found: Sequence[Hit], *, visibility: Visibility) -> list[SearchHit]:
        nodes = {n.uri: n for n in self._graph.nodes_at_uris([h.node_uri for h in found if h.node_uri], visibility=visibility)}
        return [
            SearchHit(
                ref=ref_of(h.node_uri),
                type=h.type or nodes[h.node_uri].type,
                title=nodes[h.node_uri].title,
                snippet=h.snippet,
                score=h.score,
                match=h.match,
                hits=h.hits,
            )
            for h in found
            if h.node_uri is not None and h.node_uri in nodes
        ]

    def _named(self, query: str, kinds: Collection[str] | None, visibility: Visibility) -> list[Hit]:
        from a2kay.services.search.query import Hit  # noqa: PLC0415

        nodes = self._graph.nodes_named(query.strip(), visibility=visibility)
        return [
            Hit(node_uri=n.uri, type=n.type, file=n.path or "", line=1, snippet=n.title or n.id, score=1.0, match="name")
            for n in nodes
            if n.path and n.type not in UNSEARCHED and (not kinds or n.type in kinds)
        ]
