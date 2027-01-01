"""The TV debate: its questions, and what a performance is worth.

The aim is not to answer. Each question comes with three lines: an *evasive*
one that says nothing at all (good), an *answer* that really tells the viewers
something (bad), and a *gaffe* (worse). The clock belongs to the window; the
engine only hears which line was chosen, or that time ran out.

To add a question, add a ``_question(...)`` to ``QUESTIONS``, always with the
evasive line first, then the answer, then the gaffe. The engine shuffles them
before they are shown.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from settings import DEBATE_AWARDS, DEBATE_MARKS

# The three kinds of line, in the order in which they are written below.
LINE_KINDS = ("evasive", "answer", "gaffe")


@dataclass(frozen=True)
class Question:
    """One question with its three possible lines, keyed by ``LINE_KINDS``."""

    text: str
    lines: dict[str, str]


def _question(text: str, evasive: str, answer: str, gaffe: str) -> Question:
    """Make a question from its text and its three lines.

    ``zip`` pairs the first kind with the first line, the second with the
    second and so on, and ``dict`` turns the pairs into {kind: line}.
    """

    return Question(text, dict(zip(LINE_KINDS, (evasive, answer, gaffe), strict=True)))


QUESTIONS = (
    _question("When will the new road be finished?",
              "A road is a journey, and we are all on it together.",
              "By March. I have seen the contract.",
              "There's supposed to be a road?"),
    _question("Will you raise taxes?",
              "What I want to raise is the level of this debate.",
              "Yes, by two per cent, in April.",
              "Do I pay tax? Somebody find out if I pay tax."),
    _question("Why has nobody seen the audit?",
              "Openness takes many forms, and some of them are quiet.",
              "Because it found forty mistakes.",
              "Oh, it's here. I've been sitting on it."),
    _question("Did you read the bill before you voted for it?",
              "I have always preferred to read the mood of the people.",
              "No. It had nine hundred pages.",
              "That was a bill? I thought it was the lunch menu."),
    _question("How many jobs have you created?",
              "Let us never reduce human beings to numbers.",
              "Eleven, since last year.",
              "Four. They're all my drivers."),
    _question("Are you planning to change parties?",
              "My party is the people, wherever they may be sitting.",
              "Yes, on Tuesday.",
              "Remind me, which one am I in now?"),
    _question("What does half a litre of milk cost?",
              "The cost of milk has to be seen in a global context.",
              "Twenty-eight rupees.",
              "Milk costs something?"),
    _question("Why does your manifesto promise the desert a beach?",
              "We have never been afraid of a distant horizon.",
              "That was a mistake. We are taking it out.",
              "It already has the sand. We're halfway there."),
    _question("Where were you during the vote?",
              "I was there in spirit, and it is the spirit that counts.",
              "At lunch, from one until four.",
              "What vote?"),
    _question("Is your coalition falling apart?",
              "A family that argues is a family that talks.",
              "Yes. Two of them have stopped answering the phone.",
              "Which of them told you?"),
    _question("Will you resign if you lose?",
              "I don't deal in ifs. I deal in people.",
              "Yes, that same evening.",
              "Have I lost? Nobody tells me anything."),
    _question("Why is the public library still closed?",
              "Knowledge is never closed to an open mind.",
              "We lost the key in June.",
              "It's got books in it now? Since when?"),
    _question("What did you achieve last year?",
              "Ask rather what last year achieved for all of us.",
              "We passed two bills and repaired a fountain.",
              "I learnt everybody's name. Nearly everybody's."),
    _question("Can you explain these photographs?",
              "A photograph is one moment. I think in decades.",
              "That's me, and that's the contractor.",
              "That isn't even my good side."),
    _question("Who wrote your speech?",
              "The people wrote it. I only read it aloud.",
              "An agency. We pay them every month.",
              "It says here: 'Pause for applause.'"),
    _question("Why did the project cost three times as much?",
              "You cannot put a price on progress, and we did not.",
              "The first estimate was wrong.",
              "Three? I was told four. Somebody owes me money."),
    _question("Do you support the reform or not?",
              "I support its spirit, and the spirit of those who oppose it.",
              "No. I am going to vote against it.",
              "I'll support it as soon as I find out what it is."),
    _question("When did you last take a bus?",
              "Every single day I am moved by the public.",
              "In nineteen ninety-eight.",
              "Is that the long car with strangers in it?"),
    _question("Why does one department need eleven ministers?",
              "Many hands, one vision, several chairs.",
              "We needed their votes.",
              "Eleven? Who's the new one?"),
    _question("What is your plan for the traffic?",
              "Traffic is the proof that people have somewhere to be.",
              "A ring road, open in four years.",
              "I wouldn't know. I take the helicopter."),
    _question("Do you regret anything?",
              "I only regret that we don't have time to go into that.",
              "Yes. The whole of the second year.",
              "How long have you got?"),
    _question("Is it true that you never answer a question?",
              "I'm glad you raised that, because many people raise things.",
              "Yes, that's true.",
              "Sorry, I wasn't listening. What was the question?"),
    _question("Why was the park sold?",
              "The park has moved on, and so must we.",
              "We needed thirty crore.",
              "I got a very good price. We did. The country did."),
    _question("Which promise will you keep first?",
              "We treat every promise with exactly the same respect.",
              "The street lights, by Friday.",
              "Keep them? Where would I put them?"),
    _question("How will you pay for all this?",
              "The real question is what it costs not to.",
              "By borrowing six hundred crore.",
              "With money, I suppose. Is that wrong?"),
    _question("Have you been talking to your opponents?",
              "I talk to everybody, often at the same time.",
              "Yes. We agreed on a deal last night.",
              "Only about where we should both invest."),
    _question("Why has the website been down for a week?",
              "In many ways it is simply ahead of its time.",
              "Nobody paid the bill.",
              "We have a website? Have people been writing to it?"),
    _question("Will you publish your accounts?",
              "My life is an open book, and good books take time.",
              "Yes, tonight at nine.",
              "Which set?"),
    _question("What does your ministry actually do?",
              "The better question is what it doesn't do.",
              "It issues one licence a week.",
              "I was hoping you could tell me."),
    _question("Why did you vote against your own bill?",
              "Democracy means respecting both sides, including mine.",
              "I pressed the wrong button.",
              "That one was mine?"),
    _question("Do you want to be Prime Minister?",
              "That is for the people to decide, and for me to mention.",
              "Yes. We already have the numbers.",
              "I've measured the curtains. Purely out of interest."),
    _question("Why are there files buried in the garden?",
              "A garden, like a government, needs time to settle.",
              "We were hiding them.",
              "You weren't supposed to look behind the marigolds."),
    _question("What is your message to young people?",
              "The young are our future, and the future comes later.",
              "The exams start on the ninth.",
              "Get off my lawn. It isn't dry."),
    _question("Can we see the contract?",
              "A contract is really a kind of friendship.",
              "Yes, it's public. Page nine looks bad.",
              "Not until the ink on the date is dry."),
    _question("Why do you keep changing the subject?",
              "And that brings me to this year's rainfall.",
              "Because I can't defend what we did.",
              "My adviser says you'll get tired before I do."),
    _question("How did your savings double in a year?",
              "Growth is something we want for every family.",
              "I sold a flat.",
              "Only doubled? Then they've missed some."),
    _question("What will you do in your first hundred days?",
              "We intend to hit the ground listening.",
              "Cut the licence fee by half.",
              "Unpack, mostly."),
    _question("Is the lift in the ministry working?",
              "We prefer to talk about where it is going.",
              "No. Take the stairs.",
              "There are other floors?"),
    _question("Why was the meeting held in secret?",
              "It was open to everybody who knew about it.",
              "We were dividing up the ministries.",
              "If I tell you, I'll have to invite you."),
    _question("Has the inquiry found anything?",
              "The inquiry has found its feet, and that matters.",
              "Yes, two bank accounts.",
              "Not where we've put it, no."),
    _question("What is the third point of your plan?",
              "The third point rests firmly on the first two.",
              "There isn't one. It stops at two.",
              "There's a plan?"),
    _question("Why should anybody vote for you?",
              "If you listen closely, the question answers itself.",
              "I'll have the drains fixed by June.",
              "Because I've already printed the posters."),
)

# One awkward question for each lobby, asked only of the party that signed it.
LOBBY_QUESTIONS = {
    "kursi": _question("How long do you intend to stay in that chair?",
                       "The chair belongs to the people. I merely keep it warm.",
                       "Until somebody lifts me out of it.",
                       "It reclines. Would you like to see it recline?"),
    "diggers": _question("Why has the same road been dug up four times?",
                         "Each time, we get to know the road a little better.",
                         "The contractor is paid by the hole.",
                         "Five. You've missed Tuesday's."),
    "paperwork": _question("Why does a library card need nine stamps?",
                           "Every stamp is a small celebration of the citizen.",
                           "Because the stamp makers support us.",
                           "Nine? Then mine isn't valid."),
    "gifts": _question("Who is paying for all these free mixers?",
                       "Generosity is not something one sends an invoice for.",
                       "You are, from April.",
                       "They're free. Look, I have the receipt."),
    "toll": _question("Why is there a toll on a cycle path?",
                      "Every great journey begins with a small contribution.",
                      "The operator asked us for one.",
                      "Only on the way in. You can stay there for nothing."),
    "panel": _question("Are you paid to appear on this programme?",
                       "What matters is that all nine of us are talking.",
                       "Yes, by the interruption.",
                       "Can they hear me while the others are shouting? No? Good."),
    "garland": _question("What did last week's garlands cost?",
                         "You cannot put respect on a scale. We did try.",
                         "Nine lakh, and the crane was extra.",
                         "I can't see you. Could somebody move the marigolds?"),
    "resort": _question("Why were forty MPs seen at a lake resort?",
                        "Team building is the foundation of nation building.",
                        "We were making sure they didn't switch sides.",
                        "Forty? Then two of them have got out."),
}


def score(marks: Iterable[str]) -> int:
    """Add up a performance from its marks (keys of ``DEBATE_MARKS``).

    Three dodged questions, one answer and one gaffe are worth 3 - 1 - 2 = 0.
    """

    return sum(DEBATE_MARKS[mark] for mark in marks)


def award(marks: Iterable[str]) -> int:
    """Return the points of support a performance wins, or loses if negative.

    ``DEBATE_AWARDS`` lists (score, points) from the best to the worst, and the
    first line that the score reaches counts.

    Beginner note: ``next(...)`` takes the first match and stops looking. It is
    a loop with a ``return`` in it, written in one line.
    """

    total = score(marks)
    return next(points for at_least, points in DEBATE_AWARDS if total >= at_least)
