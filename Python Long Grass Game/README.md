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

## Install and run

You need Python 3.12 or newer. In a terminal, go to this folder, install
`pygame-ce` once, and start the game:

```bash
pip install -r requirements.txt
python main.py
```

On the setup screen, choose who sits in each of the four seats, how well the
computer plays, and how fast the debate clock runs. Then press **Start a new
game**. The rules are also in the game: press **H** at any time.

## How to play

**The goal.** Months in power. At the end of every year the prime minister's
party scores 12, each partner in the government 5, and the opposition nothing.
The game lasts three terms of five years, with an election before each.

**A turn.** Roll two dice and move by *one* of them. Deal with the space you
land on, then take one action:

| Action | Cost | What it does |
|---|---|---|
| Campaign | Rs 10 cr, and 5 more for each further one in a term | wins support in one of seven regions; small regions are easier to win over |
| Court a bloc | Rs 8 cr | a regional bloc votes with you and joins you for fewer posts |
| Water the grass | Rs 6 cr | makes one of the files you have buried smaller |
| Move no confidence | nothing | may bring the government down, and then you are the first to try to form another; only from the opposition, once a year for the whole table, and it costs 3 support if it fails |
| Raise funds | nothing | brings in Rs 8 cr |

The prime minister may also table one bill a year before the action.

**The board** has 28 spaces around the House:

| Space | How many | What happens |
|---|---|---|
| Rally | 7 | win support in that region: a little for free, or more for Rs 8 cr |
| Breaking News | 4 | something happens to somebody |
| A word with a lobby | 3 | sign a lobby |
| Scandal | 3 | something about your party comes out |
| Television debate | 3 | five questions; see below |
| Session of Parliament | 3 | table a bill, whether you govern or not |
| Lake View Resort | 1 | pay Rs 12 cr and try to win over members of another party |
| Parliament (corner) | 1 | collect Rs 12 cr whenever you reach or pass it |
| Inquiry Committee (corner) | 1 | dig up the worst file that a rival has buried |
| The Long Grass (corner) | 1 | trip over a buried file, which may be anybody's |
| Election Commission (corner) | 1 | earn another recount |

**Elections.** Your support in each region becomes some of the 543 seats, with
a little luck. A good economy helps whoever is in government. If a region was
unkind to you, demand a recount. Every party has one to begin with, can earn a
second, and may use one per election. The new count may be even less kind.

**Governments.** It takes 272 seats. The largest party tries first, and offers
cabinet posts to rivals and to seven regional blocs. Posts you keep bring in
money every year, but every year in office costs support, because voters tire
of everybody. If nobody finds a majority, the largest party governs without
one.

A government falls if it loses a motion of no confidence or a money bill. After
a motion, whoever moved it tries first to form the next one, and the party that
has just fallen comes last. If nobody succeeds there is a snap election, but
only one in a term; after that, the largest party governs without a majority.

**Votes.** Players vote with all their seats. A bloc adds up how much it likes
those who vote aye and those who vote no, and sides with the stronger group. In
the government it leans a little towards the prime minister. Court the blocs
you need, and court them again: at the end of every term each one forgets a
point of goodwill.

| Bill | If it passes | If it is lost |
|---|---|---|
| Populist | support for everybody who voted for it, most of all its mover, and a poorer country | the mover loses support |
| Reform | a better economy, and one region that never forgives you | the mover loses support |
| Sell-off | money for the mover now, less from every ministry for ever, and one region that never forgives you | the mover loses support |
| Money | money for the government | the government falls |

**Scandals.** Something leaks almost every year. Admit it and take the loss,
deny it and hope for a good roll, blame the party that governed before you
(once a term, if you are in office), or pay to kick the file into the long
grass. There it gets worse every year. The worst file is found before every
election, others by inquiries or by anybody who walks across the lawn.

**Television.** Five questions, three lines each. One line says nothing at all,
which is the one you want. An honest answer costs you, and a gaffe costs more.
The clock can be normal (14 seconds a question), relaxed (28 seconds) or off.

**Money** comes in at the end of every year: Rs 2 cr for everybody, 1 more for
every 25 seats, and the earnings of your cabinet posts, which shrink with every
public asset that is sold.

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

### For your first game

- Point at things. Every space, region and lobby explains itself, and a
  campaign says how many seats it should be worth.
- When you form a government, start with the coalition that the dialog
  suggests, and look at what happens when you change it.
- Beware of a large partner. If your budget fails, it may be the next to govern,
  and it knows that.
- Twelve months a year is a lot, but five are much better than none. A place
  in somebody else's government can win the game.
- A buried file is a loan. Pay it back before the next election by watering
  the grass, or somebody else will present the bill.
- Before a vote, the dialog says which lobbies expect what from whom. The
  rival who has to vote with you may not be a friend, but is just as useful.

## Controls

Everything works with the mouse. With the keyboard:

| Key | What it does |
|---|---|
| 1 to 9, 0 | pick a choice in a dialog; 0 is the last one, and with dice the number is what the die shows |
| Enter | the first choice, or the main button |
| Space | roll the dice, close the results, or skip what is being shown |
| Esc | go back, or open the menu |
| H | the rules on one page |
| Ctrl+M | sound off and on |
| F11 or Alt+Enter | fullscreen |

A click on the board skips the wait for a computer player, and the rest of its
debate. You can click as fast as you like: new choices ignore the mouse and the
keyboard for their first 0.4 seconds, so a double click cannot decide anything
by accident. The space bar rolls the dice, but never makes any other decision.

## Sound

Every sound is computed when the game starts; there are no audio files. The
music is an original march for a brass band that has been celebrating since
noon: the second cornet is a little flat and a little late, and nobody comes
in quite on time. About forty effects go with the events of the game, from the
rattle of the dice to the crickets that answer a silent candidate. Computer
players sound exactly like human ones.

Ctrl+M, the menu and the setup screen switch all sound off and on, and the game
remembers it. Without a sound card it simply plays in silence.

## Save data

The game saves itself at the start of every turn, and counts the result as soon
as it is over. Leave whenever you like, and choose **Carry on with the saved
game** next time. A game that only computer players take part in is not saved,
and leaves your saved one alone. The files live in your own user folder, so they
survive moving or rebuilding the `.exe`:

```
%APPDATA%\The Long Grass\
    savegame.json    one game in progress
    stats.json       games played and won
    options.json     level, debate clock, sound and fullscreen
    error.log        only if something could not be read or written
```

On Linux and macOS the same folder is made in your home folder. A saved game
that turns out to be damaged is renamed to `savegame.bad.json` and never
deleted.

## The computer players

Every option is judged in the currency that wins the game: months in power. A
campaign is worth the seats it should win, a motion the months a new government
would bring, times its chance. The three levels all know the rules equally
well. A **Backbencher** misjudges a lot and says silly things on television, a
**Minister** less so, and a **Kingmaker** hardly ever.

They play by your rules and see what you see: they call the same functions as
your clicks, and never look at hidden cards or at dice that have yet to fall.

`simulation.py` plays hundreds of games without a window, to check that nobody
is favoured:

```bash
python simulation.py --games 600 --jobs 3
```

Over 600 games between Ministers, every party won 22 to 28% of the games it
played (25% is perfectly fair), every seat 22 to 27%, and no lobby's holder
more than 31%. About one government fell in each game, and in 95% of the games a
lobby made somebody vote against their own interest.

## Reading the code

The code is written to be read, also by people who are new to Python. Every
file begins with what it is for, every function has a sentence or more on what
it does, and paragraphs that start with *Beginner note* explain ideas such as
dataclasses, rounding, caching or the game loop near the code that uses them.

The game has two halves that hardly know each other:

- The **engine** (`game.py`) holds all the rules and knows nothing about
  windows. It says what it is waiting for (`game.awaiting`) and whose decision
  that is (`game.actor()`), and it offers one method for every decision.
- The **window** (`main.py`) draws what the engine says, and turns your clicks
  into calls of those methods. It never applies a rule itself.

People, computer players, tests and the simulation all use the same methods.
You can try it without a window, in a Python prompt in this folder:

```python
from game import LongGrassGame

game = LongGrassGame([("Asha", True, "bjp"), ("Ben", False, "inc"),
                      ("Chitra", False, "aap"), ("Dev", False, "tmc")], seed=1)
print(game.awaiting, game.actor())    # draft 0: seat 0 picks a lobby
print(game.options())                 # everything seat 0 may do now
```

What happens when you click **Roll the dice**:

1. `main.py` finds the button under the mouse and calls `game.roll()`.
2. The engine rolls, and waits for you to choose a die (unless both show the
   same, which leaves nothing to choose).
3. The window notices that the dice have changed, lets them tumble, and only
   then opens the dialog. `dialogs.py` has written it from the engine's state.
4. Your choice becomes `game.choose_die(0)`. The engine moves the token, looks
   up the space, and puts what follows on its *agenda*, a list of steps.
5. The window walks the token there, and then shows whatever the engine is
   waiting for next.

A good order to read the files in: `settings.py` for the numbers,
`models.py` for the words, then the docstring at the top of `game.py`, one
subject in it that interests you, and `main.py` last.

Words that you will meet everywhere:

| Word | Meaning |
|---|---|
| seat | a player's place at the table, 0 to 3 (or, about Parliament, a member of the House) |
| bloc | a regional party that no player leads |
| holder | anybody who can have members in the House: a seat number or a bloc's key |
| agenda | the steps that the engine still has to carry out, next one first |
| perk and string | what a lobby gives, and what it expects |
| page | the imaginary 1280 x 880 sheet on which everything is laid out |

### The files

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
- `settings.py` - the numbers of the rules, the layout and the pace, the
  colours, the sound recipes and the march.
- `tests/` - the test suite. `table.py` and `window.py` in it are helpers that
  put a game, or a window, into any state you need.
- `The Long Grass.spec`, `long_grass_icon.ico`, `long_grass_icon.png` - the
  build recipe and the icons.

## Changing the game

**Numbers.** Nearly every rule has its number in `settings.py`, with a comment
on what it does. What a campaign wins in each region is in the table of regions
in `board_data.py`, and the computer players' rules of thumb are at the top of
`ai.py`. Change one and start the game. If it should stay fair, run the
simulation before and after, and compare the two with the targets at the top of
`simulation.py`.

**Cards.** Add a line to `SCANDALS`, `HEADLINES` or `BILLS` in `cards.py`, or a
question to `QUESTIONS` in `debate.py`. `tests/test_content.py` fails if a text
names a party or a politician or touches religion, caste or tragedy, and
`tests/test_layout.py` if it does not fit its place on the screen. If a scandal
reminds you of a real one, change it.

**A new decision** needs five things: a method in `game.py` that carries it out,
a line in `options()`, a judge of the same name in `ai.py`, a way to choose it
in `dialogs.py` or `main.py`, and a test. `AGENTS.md` in the folder above has
the conventions of this repository.

## Tests

```bash
python -m unittest discover -s tests
```

They need neither a screen nor a sound card. With the environment variable
`LONG_GRASS_AUTOTEST=1`, `main.py` plays a whole game by itself as a smoke test
and writes no files:

```powershell
$env:LONG_GRASS_AUTOTEST = '1'
python main.py
Remove-Item Env:LONG_GRASS_AUTOTEST
```

## Building the .exe

```bash
pip install pyinstaller
pyinstaller "The Long Grass.spec"
```

The finished `The Long Grass.exe` appears in `dist\`. It is a single file that
you can copy anywhere.

## License

Part of this repository, released under the MIT License; see
[LICENSE](../LICENSE).
