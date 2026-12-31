# The Long Grass

A board game about staying in power, set in the Indian Parliament. Governing
is optional.

You lead one of eight parties for fifteen years. Win seats, buy friends with
cabinet posts, dodge questions on television, and kick every scandal into the
long grass, where it grows until somebody finds it. Whoever spends the most
months in power wins. What you did with them does not matter.

One to four people play at one computer, and the computer leads the other
parties. A game takes about 25 minutes. Built in Python with `pygame-ce`;
everything you see and hear is made in code.

## This is satire

The names of the parties are real, and everything else is invented: the
leaders, the scandals, the bills, the headlines and the lobbies. No party is
connected with this game or endorses it.

The game takes no side. All parties play by the same rules, and on average
over every possible table they start equally strong. The cards come from
shared decks and can hit anybody. The parties at the table are dealt at random
when the game starts, and you can change them.

The idea that the point of politics is to stay in office, and not to do
anything there, comes from a sketch called *Politics, The Board Game!* by the
Irish comedy group Foil Arms and Hog. The rules, texts, art and music of this
game are its own, and it is not connected with them either.

## Requirements

- Python 3.12 or newer
- `pygame-ce`

```bash
pip install -r requirements.txt
python main.py
```

## How to play

**The goal.** Months in power. At the end of every year the prime minister's
party scores 12, each partner in the government 5, and the opposition nothing.
The game lasts three terms of five years, with an election before each.

**A turn.** Roll two dice and move by *one* of them. Deal with the space you
land on, then take one action:

- **Campaign** for support in one of seven regions. Small regions are easier
  to win over. Every further campaign in a term costs more.
- **Court a bloc**, so that it votes with you and joins you for fewer posts.
- **Water the grass** over a file you have buried, to make it smaller.
- **Move no confidence** in the government. Only from the opposition, and once
  a year for the whole table.
- **Raise funds** at a dinner.

The prime minister may also table one bill a year before the action.

**Elections.** Your support in each region becomes some of the 543 seats, with
a little luck. A good economy helps whoever is in government. If a region was
unkind to you, demand a recount. It may be even less kind.

**Governments.** It takes 272 seats. The largest party tries first, and offers
cabinet posts to rivals and to seven regional blocs. Posts you keep bring in
money every year, but every year in office costs support, because voters tire
of everybody. If nobody finds a majority, the largest party governs without
one.

**Votes.** Players vote with all their seats, and a bloc follows whoever it
likes most.

| Bill | If it passes | If it is lost |
|---|---|---|
| Populist | support for everybody who voted for it, most of all its mover, and a poorer country | the mover loses support |
| Reform | a better economy, and one region that never forgives you | the mover loses support |
| Sell-off | money for the mover now, less from every ministry for ever | the mover loses support |
| Money | money for the government | the government falls |

**Scandals.** Something leaks almost every year. Admit it and take the loss,
deny it and hope for a good roll, blame the party that governed before you, or
pay to kick the file into the long grass. There it gets worse every year. The
worst file is found before every election, others by inquiries or by anybody
who walks across the lawn.

**Television.** Five questions, three lines each. One line says nothing at all,
which is the one you want. An honest answer costs you, and a gaffe costs more.
The clock can be normal, relaxed or off.

### The lobbies

You sign one of two lobbies before the first election, and up to three in all.
Each gives you something and expects something:

| Lobby | It gives you | It expects you to |
|---|---|---|
| Kursi Makers' Association | less support lost as prime minister | never admit to a scandal while in office |
| Road Diggers' Fellowship | money every year | vote for every money bill |
| Rubber Stamp and Paperwork Union | files that vanish for nothing when you kick them | never vote for a reform |
| Free Gift Suppliers' Federation | support whenever a populist bill passes | vote for every populist bill, even a rival's |
| Toll Plaza Operators' Club | a toll from rivals at every corner of the board | vote for every sell-off |
| Panel Show Federation | one gaffe a debate that is mistaken for wisdom | never refuse a debate |
| Garland Makers' Guild | campaigns that hardly get dearer | campaign at least twice a term |
| Resort Owners' Alliance | a bloc that likes you more, every year | court a bloc or poach members every term |

Break a promise once and the lobby stops helping for a while, and a rival may
sign it. Break a second one and it joins a rival, with some of your money.
Voting against your own lobby does win a little respect. Every lobby after the
first makes your new scandals worse, because somebody asks who paid.

## Controls

Everything works with the mouse. Point at a space, a region or a lobby to see
what it does. With the keyboard:

| Key | What it does |
|---|---|
| 1 to 9, 0 | pick a choice in a dialog; 0 is the last one |
| Enter | the first choice, or the main button |
| Space | roll the dice, or skip what is being shown |
| Esc | go back, or open the menu |
| H | the rules on one page |
| Ctrl+M | sound off and on |
| F11 or Alt+Enter | fullscreen |

A click on the board skips the wait for a computer player.

The game saves itself at the start of every turn. The saved game, your record
and your settings live in `%APPDATA%\The Long Grass\` (in your home folder on
Linux and macOS), so they survive moving or rebuilding the `.exe`.

## The computer players

Every option is judged in the currency that wins the game: months in power. A
campaign is worth the seats it should win, a motion the months a new government
would bring, times its chance. The three levels all know the rules equally
well. A **Backbencher** misjudges a lot and says silly things on television, a
**Minister** less so, and a **Kingmaker** hardly ever.

`simulation.py` plays hundreds of games without a window, to check that nobody
is favoured:

```bash
python simulation.py --games 600 --jobs 3
```

Over 600 games between Ministers, every party won 20 to 29% of the games it
played (25% is perfectly fair), every seat 25 to 26%, and no lobby's holder
more than 28%. About 1.3 governments fell in each game, and in 96% of them a
lobby made somebody vote against their own interest.

## Project structure

- `main.py` - the window, input, the pace of the game, and its files.
- `game.py` - all the rules, without any graphics.
- `parliament.py` - pure functions: support becomes seats, seats become votes.
- `board_data.py` - regions, parties, blocs and the 28 spaces.
- `cards.py`, `debate.py`, `lobbies.py` - the scandals, headlines and bills,
  the debate questions, and the eight lobbies.
- `models.py` - small dataclasses.
- `ai.py`, `simulation.py` - the computer players, and batches of games.
- `board_render.py`, `hemicycle.py` - the board, the half-circle of seats and
  the grass.
- `ui.py`, `dialogs.py`, `wording.py`, `lettering.py` - the panel and the
  full-page screens, the dialogs, what they say, and fonts.
- `canvas.py` - draws the 1280x880 layout at the screen's real resolution.
- `audio.py` - the synthesizer (its core is shared word for word with the other
  games in this repository).
- `settings.py` - every number you may want to change, the colours, the sound
  recipes and the march.
- `tests/` - the test suite.
- `The Long Grass.spec`, `long_grass_icon.ico`, `long_grass_icon.png` - the
  build recipe and the icons.

## Writing new cards

Add a line to `SCANDALS`, `HEADLINES` or `BILLS` in `cards.py`, or a question
to `QUESTIONS` in `debate.py`. `tests/test_content.py` fails if a text names a
party or a politician or touches religion, caste or tragedy, and
`tests/test_layout.py` if it does not fit its place on the screen. If a scandal
reminds you of a real one, change it.

## Tests

```bash
python -m unittest discover -s tests
```

With the environment variable `LONG_GRASS_AUTOTEST=1`, `main.py` plays a whole
game by itself as a smoke test and writes no files.

## Building the .exe

```bash
pip install pyinstaller
pyinstaller "The Long Grass.spec"
```

The finished `The Long Grass.exe` appears in `dist\`.
