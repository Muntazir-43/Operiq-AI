"""Deterministic metrics for versioned synthetic case labels."""

from collections.abc import Sequence

Source = tuple[str, str]
KS = (1, 3, 5)


def ranking_scores(
    ranking: Sequence[Source],
    relevant: set[Source],
) -> dict[str, dict[str, float]]:
    """Deduplicate hits within the first k chunks; missing ranks count as misses."""
    if not relevant:
        return {}
    return {
        str(k): {
            "precision": len(set(ranking[:k]) & relevant) / k,
            "recall": len(set(ranking[:k]) & relevant) / len(relevant),
        }
        for k in KS
    }
