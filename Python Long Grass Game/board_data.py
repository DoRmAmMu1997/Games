"""The fixed tables of the game: regions, parties, blocs and the 28 board spaces.

Nothing here changes during a game. The party names are real, but this is
satire: the support values are invented so that every party starts equally
strong, and no card or lobby belongs to any particular party.

The tables are written once, as readable rows. Below each stand a few look-ups
made from it, such as ``REGION_SEATS``, so that the rest of the game never has
to search a table or repeat a number.

Beginner note: ``{key: value for item in items}`` is a *dict comprehension*, a
short way to write a loop that fills a dict. ``REGION_SEATS`` goes through all
regions and stores the seats of each under its key.
"""

from __future__ import annotations

from dataclasses import dataclass

# A colour as red, green and blue, each from 0 to 255.
Color = tuple[int, int, int]


@dataclass(frozen=True)
class Region:
    """One of the seven parts of the country that vote separately.

    Attributes:

    - key: its name inside the program, such as "northeast".
    - name: its name on the screen, such as "North-East".
    - seats: how many of the Lok Sabha's 543 seats its states elect together.
    - campaign: the support that one campaign wins there. A small region is
      easier to cover, which makes up for its few seats.
    - states: the states it is made of, for the player to read.
    """

    key: str
    name: str
    seats: int
    campaign: int
    states: str


REGIONS = (
    Region("heartland", "Heartland", 139, 2, "Uttar Pradesh, Bihar, Jharkhand, Uttarakhand"),
    Region("south", "South", 132, 2,
           "Tamil Nadu, Karnataka, Andhra Pradesh, Kerala, Telangana, Puducherry and the islands"),
    Region("west", "West", 78, 3, "Maharashtra, Gujarat, Goa, Dadra and Nagar Haveli, Daman and Diu"),
    Region("north", "North", 66, 4,
           "Rajasthan, Punjab, Haryana, Delhi, Himachal, Jammu and Kashmir, Ladakh, Chandigarh"),
    Region("east", "East", 63, 4, "West Bengal, Odisha"),
    Region("central", "Central", 40, 5, "Madhya Pradesh, Chhattisgarh"),
    Region("northeast", "North-East", 25, 7,
           "Assam, Arunachal, Manipur, Meghalaya, Mizoram, Nagaland, Sikkim, Tripura"),
)
# Look-ups made from the table above.
REGION_KEYS = tuple(region.key for region in REGIONS)
REGION_SEATS = {region.key: region.seats for region in REGIONS}
REGION_CAMPAIGNS = {region.key: region.campaign for region in REGIONS}
TOTAL_SEATS = sum(REGION_SEATS.values())
# The fewest seats that are more than half of the House: 543 // 2 is 271, and one more makes 272.
MAJORITY = TOTAL_SEATS // 2 + 1
_REGION_NAMES = {region.key: region.name for region in REGIONS}


def region_name(key: str) -> str:
    """Return a region's display name, such as "North-East"."""

    return _REGION_NAMES[key]


def region_place(key: str) -> str:
    """Return a region's name for use in a sentence, such as "the North-East"."""

    return "Central India" if key == "central" else f"the {_REGION_NAMES[key]}"


@dataclass(frozen=True)
class Party:
    """A party a player can lead.

    Attributes:

    - key: its name inside the program and in saved games.
    - short: the label used everywhere on the board.
    - name: its full name, for the setup screen.
    - color: fills its token and its seats in the House.
    - accent: the rim of its token, so that two parties with similar colours
      still look different.
    - support: where it starts out popular, from 0 to 20 for each region.
    """

    key: str
    short: str
    name: str
    color: Color
    accent: Color
    support: dict[str, int]


def _support(*by_region: int) -> dict[str, int]:
    """Return a support table from seven numbers in the same order as ``REGIONS``.

    Beginner note: the star in ``*by_region`` collects all arguments in one
    tuple, so a table can be written as ``_support(7, 3, 10, 9, 5, 12, 6)``.
    ``strict=True`` makes ``zip`` complain if there are not exactly seven.
    """

    return dict(zip(REGION_KEYS, by_region, strict=True))


# Over all possible tables of four, every party wins the same number of seats
# on average (a test holds them within 1%), so choosing a party changes where a
# player starts strong but never how strong. The columns are Heartland, South,
# West, North, East, Central and North-East.
PARTIES = {
    party.key: party
    for party in (
        Party("bjp", "BJP", "Bharatiya Janata Party", (240, 126, 38), (40, 120, 62),
              _support(7, 3, 10, 9, 5, 12, 6)),
        Party("inc", "Congress", "Indian National Congress", (74, 168, 226), (240, 146, 60),
              _support(4, 8, 7, 8, 6, 9, 7)),
        Party("aap", "AAP", "Aam Aadmi Party", (0, 116, 148), (244, 208, 78),
              _support(8, 3, 9, 16, 3, 7, 2)),
        Party("tmc", "TMC", "All India Trinamool Congress", (52, 160, 82), (232, 240, 232),
              _support(7, 4, 6, 5, 16, 3, 14)),
        Party("sp", "SP", "Samajwadi Party", (222, 48, 48), (44, 150, 70),
              _support(14, 3, 6, 7, 3, 8, 1)),
        Party("dmk", "DMK", "Dravida Munnetra Kazhagam", (66, 56, 62), (214, 42, 42),
              _support(4, 16, 6, 3, 5, 2, 2)),
        Party("bsp", "BSP", "Bahujan Samaj Party", (62, 72, 176), (240, 240, 250),
              _support(14, 2, 5, 10, 2, 10, 1)),
        Party("cpim", "CPI(M)", "Communist Party of India (Marxist)", (158, 22, 56), (246, 212, 90),
              _support(2, 14, 3, 3, 14, 0, 12)),
    )
}


@dataclass(frozen=True)
class Bloc:
    """A regional party (or the Independents) that no player leads.

    Blocs win seats in every election and then look for a government to join.

    Attributes:

    - key, name, color: as for a party.
    - strength: its fixed pull in each region where it runs, on the same scale
      as a player's support. A region that is missing here counts as 0.
    """

    key: str
    name: str
    color: Color
    strength: dict[str, float]


BLOCS = {
    bloc.key: bloc
    for bloc in (
        Bloc("jdu", "JD(U)", (108, 142, 78), {"heartland": 6}),
        Bloc("sad", "SAD", (196, 152, 62), {"north": 6}),
        Bloc("ss", "Shiv Sena", (204, 116, 84), {"west": 7}),
        Bloc("tdp", "TDP", (226, 200, 82), {"south": 6}),
        Bloc("bjd", "BJD", (96, 158, 134), {"east": 7}),
        Bloc("npp", "NPP", (150, 118, 168), {"northeast": 9}),
        # The Independents run everywhere: 1.5 in every region, but 4 in the Central one.
        Bloc("ind", "Independents", (150, 146, 140), dict.fromkeys(REGION_KEYS, 1.5) | {"central": 4}),
    )
}


@dataclass(frozen=True)
class Space:
    """One space on the board.

    Attributes:

    - position: 0 to 27, clockwise from Parliament.
    - kind: what happens there. The engine handles a kind called "rally" in its
      method ``_land_rally``.
    - name: what stands on the space.
    - region: whose support a rally wins. It is set only for the seven rallies.
    """

    position: int
    kind: str
    name: str
    region: str | None = None


# Clockwise from Parliament. The kinds are spread out so that neighbours always
# differ: whichever die a player picks, the landing is a choice. Every seventh
# space, starting with the first, is a corner of the board.
_LAYOUT: tuple[tuple[str, str, str | None], ...] = (
    ("parliament", "Parliament", None),
    ("rally", "Rally: North", "north"),
    ("headline", "Breaking News", None),
    ("lobby", "A Quiet Word", None),
    ("rally", "Rally: Heartland", "heartland"),
    ("scandal", "Leaked File", None),
    ("debate", "Prime Time Debate", None),
    ("inquiry", "Inquiry Committee", None),
    ("session", "Question Hour", None),
    ("rally", "Rally: East", "east"),
    ("headline", "Breaking News", None),
    ("rally", "Rally: North-East", "northeast"),
    ("lobby", "Friends of the Party", None),
    ("scandal", "Awkward Audit", None),
    ("long_grass", "The Long Grass", None),
    ("debate", "Debate at Nine", None),
    ("rally", "Rally: South", "south"),
    ("session", "Zero Hour", None),
    ("headline", "Breaking News", None),
    ("resort", "Lake View Resort", None),
    ("rally", "Rally: Central", "central"),
    ("commission", "Election Commission", None),
    ("lobby", "Tea With a Lobby", None),
    ("rally", "Rally: West", "west"),
    ("scandal", "Old Photograph", None),
    ("headline", "Breaking News", None),
    ("debate", "Panel Discussion", None),
    ("session", "Winter Session", None),
)
# Number the rows of the layout, and find the corners: positions 0, 7, 14 and 21.
SPACES = tuple(Space(position, kind, name, region) for position, (kind, name, region) in enumerate(_LAYOUT))
SPACES_PER_SIDE = len(SPACES) // 4
CORNERS = tuple(range(0, len(SPACES), SPACES_PER_SIDE))
