"""The half-circle of 543 seats: where each one is, and who sits in it.

``seat_plan`` says where the seats are, ``sitting_order`` who sits beside whom,
and ``fill_seats`` puts the two together: seat number 1 on the far left belongs
to the first party in the order, and so on to the far right.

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

    Beginner note: a point on a circle is found with ``cos`` and ``sin``. The
    angle starts at pi (180 degrees), which is the far left, and goes down to
    0, which is the far right.
    """

    # The radius of each row, evenly spaced from the innermost to the outermost.
    step = (outer - inner) / (rows - 1)
    radii = [inner + step * row for row in range(rows)]
    # The same fair sharing that turns votes into seats: here it decides how
    # many of the 543 chairs stand in each row.
    share = allocate(seats, dict(enumerate(radii)))
    places = []
    for row, radius in enumerate(radii):
        count = share[row]
        for place in range(count):
            # The first chair of a row stands at the far left and the last at
            # the far right, with equal steps between them.
            angle = math.pi * (1 - place / (count - 1))
            places.append((angle, radius))
    # From left to right, which is from the largest angle to the smallest, and
    # from the inside out where two seats have the same angle.
    places.sort(key=lambda place: (-place[0], place[1]))
    return [(radius * math.cos(angle), -radius * abs(math.sin(angle))) for angle, radius in places]


def sitting_order(house: Mapping[Holder, int], government: Sequence[Holder]) -> list[Holder]:
    """Return everybody with seats from left to right: the PM, the rest of the government, and the others.

    ``house`` says how many seats each has, and ``government`` lists its
    members with the PM first (it is empty when nobody governs). Behind the PM,
    and among the others, the larger groups sit further left.

    Because the government sits together on the left, one look at the middle of
    the chart shows whether it has a majority.
    """

    def by_size(holders: Collection[Holder]) -> list[Holder]:
        """Sort by seats, largest first."""

        return sorted((holder for holder in holders if house[holder]), key=lambda holder: -house[holder])

    others = [holder for holder in house if holder not in government]
    # The star unpacks each part into one long list. ``government[:1]`` is the
    # PM, or nothing if there is no government, so no special case is needed.
    return [*(holder for holder in government[:1] if house[holder]), *by_size(government[1:]), *by_size(others)]


def fill_seats(house: Mapping[Holder, int], order: Sequence[Holder], seats: int) -> list[Holder | None]:
    """Return who sits in each seat, in the order of ``seat_plan``. Seats left over are None.

    ``order`` is repeated by seats: a party with 3 seats and one with 2 become
    [a, a, a, b, b]. Seats are left over before the first election, and on
    election night while regions are still counting.
    """

    filled: list[Holder | None] = [holder for holder in order for _ in range(house[holder])]
    return filled + [None] * (seats - len(filled))
