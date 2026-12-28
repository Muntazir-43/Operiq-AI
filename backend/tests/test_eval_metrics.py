"""Small ranking example with duplicate chunks, short lists and absent labels."""

from eval.metrics import ranking_scores


def test_ranking_metrics_use_unique_labeled_sections_and_fixed_k() -> None:
    first, second, noise = ("02", "Page 1"), ("07", "MFA"), ("01", "Holidays")
    assert ranking_scores([first, first, noise, second], {first, second}) == {
        "1": {"precision": 1.0, "recall": 0.5},
        "3": {"precision": 1 / 3, "recall": 0.5},
        "5": {"precision": 0.4, "recall": 1.0},
    }
    assert ranking_scores([first], set()) == {}
