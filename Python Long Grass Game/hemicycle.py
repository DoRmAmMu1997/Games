"""The half-circle of 543 seats: where each one is, and who sits in it.

These are pure functions about points and lists. ``board_render.py`` draws the
result, so the chart can be tested without a window.
"""

from __future__ import annotations

import math
from collections.abc import Collection, Mapping, Sequence

from parliament import Holder, allocate


def seat_plan(seats: int, inner: float, outer: float, rows: int) -> list[tuple[float, float]]:
    """Return the seats' positions around (0, 0), from the far left to the far right.

    The rows are half-circles from radius ``inner`` to ``outer``; y grows
    downwards as on a screen, so every seat has a y of 0 or less.

    Beginner note: a longer row holds more seats, in proportion to its radius,
    so the space between neighbours is the same everywhere. Sorting the seats
    by their angle makes every group of neighbours in the list a neat slice of
    the half-circle, like a slice of cake.
    """

    step = (outer - inner) / (rows - 1)
    radii = [inner + step * row for row in range(rows)]
    share = allocate(seats, dict(enumerate(radii)))
    places = []
    for row, radius in enumerate(radii):
        count = share[row]
        for place in range(count):
            angle = math.pi * (1 - place / (count - 1))
            places.append((angle, radius))
    places.sort(key=lambda place: (-place[0], place[1]))
    return [(radius * math.cos(angle), -radius * abs(math.sin(angle))) for angle, radius in places]


def sitting_order(house: Mapping[Holder, int], government: Sequence[Holder]) -> list[Holder]:
    """Return everybody with seats from left to right: the PM, partners, blocs in office, and then the rest.

    ``government`` starts with the PM. Behind it, and among the others, the
    larger groups sit further left.
    """

    def by_size(holders: Collection[Holder]) -> list[Holder]:
        """Sort by seats, largest first."""

        return sorted((holder for holder in holders if house[holder]), key=lambda holder: -house[holder])

    others = [holder for holder in house if holder not in government]
    return [*(holder for holder in government[:1] if house[holder]), *by_size(government[1:]), *by_size(others)]


def fill_seats(house: Mapping[Holder, int], order: Sequence[Holder], seats: int) -> list[Holder | None]:
    """Return who sits in each seat, in the order of ``seat_plan``. Seats left over are None."""

    filled: list[Holder | None] = [holder for holder in order for _ in range(house[holder])]
    return filled + [None] * (seats - len(filled))
