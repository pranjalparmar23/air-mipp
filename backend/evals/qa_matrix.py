"""The end-to-end QA matrix: which interviews to run, and what the scripted candidate says.

Phase 9 task 17 asks for three interviews in every role family, voice on and off. This file
only decides the list. It runs nothing, calls nothing and needs no network, no database
and no model. `evals/run_qa.py` (the next step) takes the list and plays each interview
through the real HTTP API.

The 36 interviews are 12 role families times 3 interview types:

    technical and behavioral    every family has both
    a third type                chosen so the types that only some families can take
                                (situational, case, board, panel, phone-screen, campus-hr)
                                are all tried; a family only gets a type its registry
                                entry recommends it for

Everything else is spread so a first run of one interview per family (`per_family=1`) is
already a mixed sample:

    level      each family's three interviews are at three different levels, and
               the first interviews of the 12 families cover all six levels twice
    type       the first interview of a family is technical for a third of the families,
               behavioral for a third and the third type for the rest
    voice      every second interview starts with `voice: true` (18 on, 18 off)

`voice: true` only switches the voice features on for the session. The scripted candidate
types every answer, because a script has no microphone. Speaking, the microphone consent
and the spoken questions are the manual checklist (Decision 17).

The candidate's answers are invented, ordinary and not about any one question: this is a
test of the plumbing (does an interview start, continue, end and get scored), not of how
well the model scores. How well it scores is the calibration set's job. The same ten
answers are used in a different order for each interview.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from app.registry import (
    get_family,
    list_families,
    list_interview_types,
    list_levels,
)

CORE_TYPES = ("technical", "behavioral")
PER_FAMILY = 3

ANSWER_BANK: tuple[str, ...] = (
    "I would start by making sure I understand what we are trying to achieve and who is "
    "affected. Then I would write down what I already know and what I still need to find "
    "out, and ask the people closest to the problem. Once I had the facts I would pick the "
    "simplest option that solves it, tell the team why, and check afterwards that it worked.",
    "In my last role I had a similar situation. I set a clear goal with my manager, split the "
    "work into small parts and finished the most urgent one first. It took longer than I "
    "planned, so I told everyone early instead of waiting. We delivered a week late but "
    "without mistakes, and I now add extra time to my plans.",
    "I am not sure I have the full answer, but I would begin with the basics and test my "
    "idea on a small example before using it everywhere. If it failed I would look for what "
    "was different from my example. I would also ask a more experienced colleague to review "
    "my reasoning.",
    "First I would listen to everyone involved, because people often want different things "
    "and only say so late. I would put the options side by side with the cost, time and risk "
    "of each, and recommend one. If my manager preferred another option, I would explain my "
    "concern once and then support the decision.",
    "um so basically i would try to find the cause first and not guess. i would check what "
    "changed recently and compare it with when it was working. after that i would fix it "
    "and write what happened so the next person does not lose the same time.",
    "My approach is to keep it simple. I decide what matters most, do that first, and say no "
    "or not yet to the rest. I check in with the people waiting on me at a fixed time each "
    "day so nobody is surprised. When something changes I update the plan the same day.",
    "I once disagreed with a colleague about how to do a task. We each explained our reason, "
    "found that we wanted the same result, and tried her way on one small piece first. It "
    "worked better than mine, so we used it. I learned to ask for the reason behind a "
    "suggestion before arguing about it.",
    "I would follow the standard procedure where there is one, because it exists for a "
    "reason, and I would keep a short record of what I did and why. If the procedure did not "
    "fit the case, I would stop and ask before doing anything I could not undo.",
    "What interests me about this role is that the work is practical and the result can be "
    "seen. I have done related work in projects and in a short internship, and the part I "
    "enjoy most is turning a vague request into a clear plan. I am still weaker at "
    "estimating time, and I am working on it.",
    "I would explain it in plain words first, then add the detail. For someone new I would "
    "use one example from daily work, ask them to say it back in their own words, and fix "
    "anything that was unclear. Good explaining is checking that the other person "
    "understood, not only saying the right thing.",
)

# The longest interview any type allows. Every interview carries this many answers, so an
# interview that runs to its full length never runs out.
MAX_ANSWERS = 10


@dataclass(frozen=True)
class QAInterview:
    """One interview of the QA run: how to start it and what the candidate types."""

    id: str
    role_family: str
    role: str
    level: str
    interview_type: str
    voice: bool
    max_questions: int
    answers: tuple[str, ...]
    position: int  # 0, 1 or 2: this is the family's first, second or third interview

    def start_payload(self) -> dict[str, object]:
        """The body of `POST /api/candidate/interview/start`."""
        return {
            "role": self.role,
            "role_family": self.role_family,
            "level": self.level,
            "interview_type": self.interview_type,
            "max_questions": self.max_questions,
            "language": "en",
            "voice": self.voice,
        }


def _family_ids() -> list[str]:
    return [f.id for f in list_families() if f.selectable]


def _third_types() -> dict[str, str]:
    """The third interview type of each family.

    A type is given to the family that has the fewest choices first, and a family takes
    the type that has been used least so far (a tie goes to the registry order), so the
    types that few families can take are not used up by the others. The same registry
    always gives the same answer.
    """
    types = [t for t in list_interview_types() if t.id not in CORE_TYPES]
    order = {t.id: n for n, t in enumerate(types)}
    options: dict[str, list[str]] = {
        fam: [t.id for t in types if fam in t.recommended_families]
        for fam in _family_ids()
    }
    used = {t.id: 0 for t in types}
    chosen: dict[str, str] = {}
    for fam in sorted(options, key=lambda f: (len(options[f]), _family_ids().index(f))):
        if not options[fam]:
            raise ValueError(f"role family {fam!r} has no third interview type")
        pick = min(options[fam], key=lambda t: (used[t], order[t]))
        used[pick] += 1
        chosen[fam] = pick
    return chosen


def _answers_for(index: int) -> tuple[str, ...]:
    """The ten answers, started at a different one for every interview."""
    n = len(ANSWER_BANK)
    return tuple(ANSWER_BANK[(index + j) % n] for j in range(MAX_ANSWERS))


def build_matrix(
    per_family: int = PER_FAMILY,
    families: Sequence[str] | None = None,
    max_questions: int | None = None,
) -> list[QAInterview]:
    """The interviews to run, in the order of the registry (family by family).

    `per_family` is how many of each family's three interviews to keep (1 to 3: the first
    keeps the family's first interview, and so on). `families` limits the run to some
    families. `max_questions` replaces the length of every interview (it must be allowed by
    every type in the run); by default each interview has the usual length of its type.
    """
    if not 1 <= per_family <= PER_FAMILY:
        raise ValueError(f"per_family must be from 1 to {PER_FAMILY}, not {per_family}")
    all_families = _family_ids()
    wanted = list(families) if families is not None else all_families
    unknown = [f for f in wanted if f not in all_families]
    if unknown:
        raise ValueError(f"unknown role family: {', '.join(unknown)}")
    levels = [lv.id for lv in list_levels()]
    thirds = _third_types()
    by_id = {t.id: t for t in list_interview_types()}

    interviews: list[QAInterview] = []
    for f_index, fam in enumerate(all_families):
        if fam not in wanted:
            continue
        family = get_family(fam)
        if family is None or not family.example_roles:
            raise ValueError(f"role family {fam!r} has no example role")
        kinds = [*CORE_TYPES, thirds[fam]]
        shift = f_index % PER_FAMILY
        kinds = kinds[shift:] + kinds[:shift]
        for position in range(per_family):
            number = f_index * PER_FAMILY + position
            kind = by_id[kinds[position]]
            length = kind.questions.default if max_questions is None else max_questions
            if not kind.questions.minimum <= length <= kind.questions.maximum:
                raise ValueError(
                    f"{kind.id} interviews have {kind.questions.minimum} to "
                    f"{kind.questions.maximum} questions, not {length}"
                )
            interviews.append(
                QAInterview(
                    id=f"qa-{number + 1:02d}",
                    role_family=fam,
                    role=family.example_roles[0],
                    level=levels[(f_index + 2 * position) % len(levels)],
                    interview_type=kind.id,
                    voice=number % 2 == 0,
                    max_questions=length,
                    answers=_answers_for(number),
                    position=position,
                )
            )
    return interviews


def describe(interviews: Sequence[QAInterview]) -> str:
    """A table of the plan, one line for each interview (for `--dry-run`)."""
    if not interviews:
        return "No interviews selected."
    lines = [
        f"{'id':<7}{'family':<22}{'type':<14}{'level':<11}{'voice':<7}{'questions'}"
    ]
    for i in interviews:
        lines.append(
            f"{i.id:<7}{i.role_family:<22}{i.interview_type:<14}{i.level:<11}"
            f"{'on' if i.voice else 'off':<7}{i.max_questions}"
        )
    return "\n".join(lines)
