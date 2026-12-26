# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Counting for the evaluator (D36): a maximum one-to-one matching, rates that are None when there is
nothing to divide by, and 95% intervals that say how little a small sample proves."""
from __future__ import annotations

from math import sqrt
from typing import Callable, Hashable, Iterable


def maximum_matching(left: Iterable[Hashable], options: Callable[[Hashable], list]) -> dict:
    """{left: right}: as many pairs as possible, each item used once (augmenting paths, Kuhn).

    `options(x)` lists what x may be paired with, best first. Taking the first free option for each item
    in turn can block a later item that had only that one, so the score depended on the order of events."""
    left = list(left)
    opts = {x: list(options(x)) for x in left}
    owner: dict = {}

    def place(x, seen: set) -> bool:
        for y in opts[x]:
            if y in seen:
                continue
            seen.add(y)
            if y not in owner or place(owner[y], seen):
                owner[y] = x
                return True
        return False
    for x in left:
        place(x, set())
    return {x: y for y, x in owner.items()}


def ratio(hits: int, of: int) -> float | None:
    """None when there is nothing to measure: 0.0 would read as 'measured, all wrong'."""
    return round(hits / of, 3) if of else None


def wilson(hits: int, of: int, z: float = 1.96) -> list[float] | None:
    """95% Wilson interval of a proportion. It treats the items as independent; events of one document
    are not quite, so the true uncertainty is larger, never smaller."""
    if not of:
        return None
    p, d = hits / of, 1 + z * z / of
    mid, half = (p + z * z / (2 * of)) / d, z * sqrt(p * (1 - p) / of + z * z / (4 * of * of)) / d
    return [round(max(0.0, mid - half), 3), round(min(1.0, mid + half), 3)]


def prf(tp: int, fp: int, fn: int) -> dict:
    """Precision, recall and F1 from counts, with intervals for the two proportions."""
    return {"precision": ratio(tp, tp + fp), "recall": ratio(tp, tp + fn), "f1": ratio(2 * tp, 2 * tp + fp + fn),
            "precision_ci95": wilson(tp, tp + fp), "recall_ci95": wilson(tp, tp + fn)}


def shown(x: float | None, digits: int = 3) -> str:
    return "n/a" if x is None else f"{x:.{digits}f}"
