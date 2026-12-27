"""Per-job views of the model budget: status rows, doctor findings, the stats summary.

They read the job manifests, so they live with the jobs; the attempts ledger itself
(`a2kay.services.llm.budget`) knows no job file.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC
from typing import TYPE_CHECKING

from a2kay.core.typed_errors import InvalidArgumentError
from a2kay.services.jobs.manifest import discover_all
from a2kay.services.llm.budget import ModelAttempts, daily_limit
from a2kay.wire.models import ModelBudgetSummary, SchemaFindingRow

if TYPE_CHECKING:
    from a2kay.core.vault.layout import VaultLayout


@dataclass(frozen=True)
class BudgetStatus:
    job: str
    day: str
    limit: int
    used: int
    error: str | None = None
    refused: bool = False

    @property
    def exhausted(self) -> bool:
        return self.error is not None or self.used >= self.limit


def job_budgets(layout: VaultLayout) -> list[BudgetStatus]:
    """Read model jobs and accounting without probing a provider or creating a store."""
    store = ModelAttempts(layout.runs_db)
    day = store.clock().astimezone(UTC).date().isoformat()
    rows: list[BudgetStatus] = []
    for record in discover_all(layout.jobs_dir):
        meta = record.meta
        if not record.valid or meta is None or "llm" not in meta.needs:
            continue
        try:
            limit = daily_limit(layout.registry_path, meta.name)
            error = None
        except InvalidArgumentError as exc:
            limit, error = 0, str(exc)
        rows.append(BudgetStatus(meta.name, day, limit, store.used(meta.name, day=day), error, store.refused(meta.name, day=day)))
    return rows


def budget_findings(rows: list[BudgetStatus]) -> list[SchemaFindingRow]:
    """Doctor findings name the job and the explicit configuration needed to unblock it."""
    return [
        SchemaFindingRow(
            type="job",
            check="model_budget_exhausted",
            reason=f"{r.job}: {r.error or f'{r.used}/{r.limit} attempts used on {r.day} UTC'}; "
            f"review llm.daily_attempt_limits.{r.job} in the machine registry; default zero; no dollar ceiling",
        )
        for r in rows
        if r.error or (r.exhausted and r.refused)
    ]


def budget_summary(layout: VaultLayout) -> ModelBudgetSummary | None:
    """Bounded aggregate for the explicitly requested stats view."""
    rows = [r for r in job_budgets(layout) if r.used or r.refused or r.error]
    if not rows:
        return None
    return ModelBudgetSummary(day=rows[0].day, jobs=len(rows), attempts=sum(r.used for r in rows), exhausted=sum(r.exhausted for r in rows))
