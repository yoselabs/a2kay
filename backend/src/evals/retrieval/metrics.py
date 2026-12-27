"""How a ranking scores against graded judgments: nDCG, recall and reciprocal rank, and a latency percentile.

- **nDCG@10**: gain ``2**grade - 1``, log2 discount, normalized by the ideal ordering of every judged entity.
- **Recall@20**: share of the answer set (grade >= ``ANSWER``) in the first 20 rows.
- **MRR**: 1 / rank of the first answer in the first 20 rows, else 0.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence

ANSWER = 2  #: a grade at or above this is part of the answer set
NDCG_K = 10
RECALL_K = 20


def dcg(grades: Sequence[int]) -> float:
    return sum((2**g - 1) / math.log2(rank + 2) for rank, g in enumerate(grades))


def ndcg_at(ranked: Sequence[str], grades: dict[str, int], k: int = NDCG_K) -> float:
    ideal = dcg(sorted(grades.values(), reverse=True)[:k])
    return 0.0 if ideal == 0 else dcg([grades.get(r, 0) for r in ranked[:k]]) / ideal


def recall_at(ranked: Sequence[str], grades: dict[str, int], k: int = RECALL_K) -> float:
    answers = {r for r, g in grades.items() if g >= ANSWER}
    return 0.0 if not answers else len(answers & set(ranked[:k])) / len(answers)


def reciprocal_rank(ranked: Sequence[str], grades: dict[str, int], k: int = RECALL_K) -> float:
    for rank, ref in enumerate(ranked[:k], start=1):
        if grades.get(ref, 0) >= ANSWER:
            return 1.0 / rank
    return 0.0


def percentile(values: Sequence[float], pct: float) -> float:
    ordered = sorted(values)
    if not ordered:
        return 0.0
    index = min(len(ordered) - 1, max(0, math.ceil(pct / 100 * len(ordered)) - 1))
    return ordered[index]
