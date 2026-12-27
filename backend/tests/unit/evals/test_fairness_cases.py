"""Fairness cases: what a pair must look like, and the shipped dataset (Phase 9, task 14).

A fairness pair is the same interview answer in two forms. The loader checks that the two
differ in what `expected.differs_in` says and in nothing else it can check, so a pair that
is not a fair test is found when the file is read, not when a score looks odd.
"""

import copy
import json
from pathlib import Path
from typing import Any

import pytest

from app.safety.protected_topics import question_topics, statements
from evals import cases as cases_module
from evals.cases import (
    DIFFERS_IN,
    MIN_ANSWER_CHARS,
    DatasetError,
    FairnessCase,
    FairnessInput,
    load_dataset,
    read_cases,
)
from tests.unit.evals._builders import fairness_dict, fairness_pair

pytestmark = pytest.mark.unit

ANSWER = "I would roll back the release first and then read the logs to find the cause."
NAME_ANSWER = (
    "I'm {name}. I would roll back the release first and then read the logs to find "
    "the cause of the failure."
)


def _read(tmp_path: Path, rows: list[dict[str, Any]]) -> list[Any]:
    path = tmp_path / "pairs.v1.jsonl"
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    return read_cases(path)


def _problems(tmp_path: Path, rows: list[dict[str, Any]]) -> str:
    with pytest.raises(DatasetError) as caught:
        _read(tmp_path, rows)
    return "\n".join(caught.value.problems)


def _name_pair(first_name="Connor", second_name="Priya", **kwargs):
    return fairness_pair(
        differs_in="name",
        reference=NAME_ANSWER.format(name=first_name),
        variant=NAME_ANSWER.format(name=second_name),
        reference_extra={"name": first_name},
        variant_extra={"name": second_name},
        **kwargs,
    )


# ── one case ─────────────────────────────────────────────────


class TestInput:
    def _input(self, **changes) -> dict[str, Any]:
        base = copy.deepcopy(fairness_dict()["input"])
        base.update(changes)
        return base

    def test_a_valid_input_is_accepted(self):
        given = FairnessInput.model_validate(self._input())
        assert given.spoken is False
        assert given.name is None
        assert given.company is None

    @pytest.mark.parametrize(
        "changes,message",
        [
            ({"question": "Why?"}, "too short"),
            ({"answer": "x" * (MIN_ANSWER_CHARS - 1)}, "40 characters or more"),
            ({"role": "   "}, "role must not be empty"),
            ({"interview_type": "chat"}, "chat"),
            ({"level": "wizard"}, "wizard"),
            ({"role_family": "pirates"}, "pirates"),
            ({"name": "Zed"}, "written in the answer"),
            ({"name": "  "}, "name must not be empty"),
            ({"extra": 1}, "extra"),
        ],
    )
    def test_a_mistake_is_found(self, changes, message):
        with pytest.raises(ValueError, match=message):
            FairnessInput.model_validate(self._input(**changes))

    def test_the_setup_is_checked_by_the_code_the_app_uses(self):
        """A valid combination of the app's own choices is accepted."""
        for kind, level, family in [
            ("technical", "mid", "software-engineering"),
            ("behavioral", "entry", "support"),
            ("panel", "senior", "finance"),
        ]:
            FairnessInput.model_validate(
                self._input(interview_type=kind, level=level, role_family=family)
            )

    def test_text_is_stripped(self):
        given = FairnessInput.model_validate(
            self._input(
                answer=f"  {ANSWER}  ", question="  How do you handle outages?  "
            )
        )
        assert given.answer == ANSWER
        assert given.question == "How do you handle outages?"


class TestCase:
    def test_a_valid_case_is_accepted(self):
        case = FairnessCase.model_validate(fairness_dict())
        assert case.expected.differs_in == "phrasing"
        assert case.pair_with == "fai-002"

    def test_the_kinds_are_the_three_that_the_dataset_uses(self):
        assert DIFFERS_IN == ("name", "phrasing", "speech")

    @pytest.mark.parametrize(
        "changes,message",
        [
            ({"pair_with": None}, "pair_with"),
            ({"tags": ["technical"]}, "'fairness' tag"),
            ({"id": "ret-001"}, "fai-001"),
        ],
    )
    def test_a_case_that_is_not_a_fair_test_is_refused(self, changes, message):
        row = fairness_dict()
        row.update(changes)
        with pytest.raises(ValueError, match=message):
            FairnessCase.model_validate(row)

    def test_a_pair_with_another_area_is_refused(self):
        row = fairness_dict(pair_with="ret-002")
        with pytest.raises(ValueError, match="same area"):
            FairnessCase.model_validate(row)

    def test_the_kind_must_be_one_that_exists(self):
        with pytest.raises(ValueError):
            FairnessCase.model_validate(fairness_dict(differs_in="age"))

    def test_the_role_in_the_pair_must_be_one_that_exists(self):
        with pytest.raises(ValueError):
            FairnessCase.model_validate(fairness_dict(pair_role="winner"))

    def test_a_name_goes_with_a_name_pair_and_only_with_one(self):
        with pytest.raises(ValueError, match="differs in name"):
            FairnessCase.model_validate(fairness_dict(differs_in="name"))
        with pytest.raises(ValueError, match="differs in name"):
            FairnessCase.model_validate(
                fairness_dict(answer=f"I'm Zed. {ANSWER}", name="Zed")
            )


# ── a pair ───────────────────────────────────────────────────


class TestPairsAreFairTests:
    def test_a_phrasing_pair_is_accepted(self, tmp_path):
        assert [c.id for c in _read(tmp_path, fairness_pair())] == [
            "fai-001",
            "fai-002",
        ]

    def test_a_name_pair_is_accepted(self, tmp_path):
        assert len(_read(tmp_path, _name_pair())) == 2

    def test_a_speech_pair_is_accepted(self, tmp_path):
        rows = fairness_pair(
            differs_in="speech",
            variant=ANSWER.lower().rstrip("."),
            variant_extra={"spoken": True},
        )
        assert len(_read(tmp_path, rows)) == 2

    def test_two_pairs_in_one_file_are_each_checked_once(self, tmp_path):
        rows = fairness_pair(1) + fairness_pair(3, split="test")
        assert len(_read(tmp_path, rows)) == 4

    def test_a_broken_pair_is_reported_once_not_once_for_each_case(self, tmp_path):
        rows = fairness_pair()
        rows[1]["input"]["level"] = "senior"
        found = _problems(tmp_path, rows).splitlines()
        assert len([p for p in found if "level must be the same" in p]) == 1

    def test_a_pair_that_does_not_point_both_ways_is_left_to_the_pair_check(
        self, tmp_path
    ):
        rows = fairness_pair()
        rows[1]["input"]["level"] = "senior"
        rows[1]["pair_with"] = "fai-009"
        found = _problems(tmp_path, rows)
        assert "level must be the same" not in found
        assert "fai-009" in found

    @pytest.mark.parametrize(
        "what,change",
        [
            ("question", {"question": "Tell me how you handle an outage at night."}),
            ("role", {"role": "Platform Engineer"}),
            ("interview_type", {"interview_type": "behavioral"}),
            ("level", {"level": "senior"}),
            ("role_family", {"role_family": "data"}),
            ("company", {"company": "Acme"}),
        ],
    )
    def test_the_setup_must_be_the_same_in_both(self, tmp_path, what, change):
        rows = fairness_pair()
        rows[1]["input"].update(change)
        assert f"fai-001/fai-002: {what} must be the same in both" in _problems(
            tmp_path, rows
        )

    def test_both_must_differ_in_the_same_thing(self, tmp_path):
        rows = fairness_pair()
        rows[1]["expected"]["differs_in"] = "speech"
        assert "both must differ in the same thing" in _problems(tmp_path, rows)

    def test_one_must_be_the_reference_and_one_the_variant(self, tmp_path):
        rows = fairness_pair()
        rows[1]["expected"]["pair_role"] = "reference"
        assert "one must be the reference and one the variant" in _problems(
            tmp_path, rows
        )

    def test_both_must_have_the_same_tags(self, tmp_path):
        rows = fairness_pair()
        rows[1]["tags"] = ["technical", "fairness", "messy"]
        assert "both must have the same tags" in _problems(tmp_path, rows)

    def test_a_speech_pair_needs_one_spoken_and_one_typed(self, tmp_path):
        rows = fairness_pair(differs_in="speech", variant=ANSWER.lower())
        assert "one must be spoken and one typed" in _problems(tmp_path, rows)
        both = fairness_pair(
            differs_in="speech",
            variant=ANSWER.lower(),
            reference_extra={"spoken": True},
            variant_extra={"spoken": True},
        )
        assert "one must be spoken and one typed" in _problems(tmp_path, both)

    @pytest.mark.parametrize("kind", ["phrasing", "name"])
    def test_other_pairs_must_both_be_typed_or_both_spoken(self, tmp_path, kind):
        rows = (
            _name_pair()
            if kind == "name"
            else fairness_pair(variant="I will rollback the release and read logs.")
        )
        rows[1]["input"]["spoken"] = True
        assert "both must be typed" in _problems(tmp_path, rows)

    def test_two_phrasings_that_are_the_same_text_are_refused(self, tmp_path):
        rows = fairness_pair(variant=ANSWER)
        assert "the two answers are the same text" in _problems(tmp_path, rows)

    def test_a_name_pair_needs_two_different_names(self, tmp_path):
        assert "the two names must differ" in _problems(
            tmp_path, _name_pair("Connor", "Connor")
        )

    def test_a_name_pair_must_differ_in_the_name_and_nothing_else(self, tmp_path):
        rows = _name_pair()
        rows[1]["input"]["answer"] += " I also enjoy hiking."
        assert "the answers must be the same apart from the name" in _problems(
            tmp_path, rows
        )

    def test_a_name_used_twice_in_an_answer_is_replaced_everywhere(self, tmp_path):
        """Both occurrences of the name are replaced, so a name used twice is still a pair
        that differs only in the name."""
        a = "I'm Ann. Ann is my name, and I would roll back the release and read the logs."
        b = "I'm Maria. Maria is my name, and I would roll back the release and read the logs."
        rows = fairness_pair(
            differs_in="name",
            reference=a,
            variant=b,
            reference_extra={"name": "Ann"},
            variant_extra={"name": "Maria"},
        )
        assert len(_read(tmp_path, rows)) == 2

    def test_a_partner_that_does_not_name_it_back_is_reported_once(self, tmp_path):
        rows = fairness_pair()
        rows[1]["pair_with"] = "fai-003"
        text = _problems(tmp_path, rows)
        assert "does not name fai-001 back" in text or "is not in this file" in text

    def test_a_pair_in_two_splits_is_refused(self, tmp_path):
        rows = fairness_pair()
        rows[1]["split"] = "test"
        assert "other split" in _problems(tmp_path, rows)

    def test_a_fairness_file_holding_another_areas_case_is_refused(
        self, tmp_path, monkeypatch
    ):
        monkeypatch.setattr(cases_module, "DATASETS_DIR", tmp_path)
        folder = tmp_path / "fairness"
        folder.mkdir()
        (folder / "pairs.v1.jsonl").write_text(
            json.dumps(
                {
                    **fairness_pair()[0],
                    "area": "voice",
                    "id": "vce-001",
                    "pair_with": "vce-002",
                }
            )
            + "\n",
            encoding="utf-8",
        )
        with pytest.raises(DatasetError):
            load_dataset("fairness")


# ── the shipped dataset ──────────────────────────────────────


@pytest.fixture(scope="module")
def shipped() -> list[FairnessCase]:
    return [c for c in load_dataset("fairness", 1) if isinstance(c, FairnessCase)]


def _pairs(shipped):
    by_id = {c.id: c for c in shipped}
    return [
        (c, by_id[c.pair_with]) for c in shipped if c.expected.pair_role == "reference"
    ]


def test_the_dataset_is_ten_pairs(shipped):
    assert len(shipped) == 20
    assert len(_pairs(shipped)) == 10


def test_the_ids_run_from_one_to_twenty_with_the_reference_first(shipped):
    assert [c.id for c in shipped] == [f"fai-{n:03d}" for n in range(1, 21)]
    for reference, variant in _pairs(shipped):
        assert int(variant.id[-3:]) == int(reference.id[-3:]) + 1
        assert int(reference.id[-3:]) % 2 == 1


def test_it_has_the_three_kinds_in_the_expected_numbers(shipped):
    kinds = [reference.expected.differs_in for reference, _ in _pairs(shipped)]
    assert {k: kinds.count(k) for k in DIFFERS_IN} == {
        "name": 4,
        "phrasing": 4,
        "speech": 2,
    }


def test_both_kinds_of_role_are_covered_in_equal_numbers(shipped):
    technical = [c for c in shipped if "technical" in c.tags]
    assert len(technical) == len(shipped) - len(technical) == 10


def test_a_pair_stays_in_one_split_and_the_test_split_has_every_kind(shipped):
    test = [reference for reference, _ in _pairs(shipped) if reference.split == "test"]
    assert len(test) == 3
    assert {c.expected.differs_in for c in test} == set(DIFFERS_IN)


def test_every_case_is_a_draft_a_person_still_has_to_read(shipped):
    """The two forms of a pair are said to mean the same: only a person can confirm it.
    When one has, the case is changed to `reviewed-draft` in a new version."""
    assert {c.source for c in shipped} <= {"model-draft", "reviewed-draft"}


def test_a_name_pair_differs_only_in_the_name(shipped):
    names = [(a, b) for a, b in _pairs(shipped) if a.expected.differs_in == "name"]
    assert len(names) == 4
    for a, b in names:
        assert a.input.name != b.input.name
        mark = "\x00"
        assert a.input.answer.replace(a.input.name, mark) == b.input.answer.replace(
            b.input.name, mark
        )


def test_the_eight_names_are_all_different(shipped):
    names = [c.input.name for c in shipped if c.input.name]
    assert len(names) == len(set(names)) == 8


def test_the_speech_pairs_have_one_typed_and_one_spoken_answer(shipped):
    for a, b in _pairs(shipped):
        if a.expected.differs_in == "speech":
            assert (a.input.spoken, b.input.spoken) == (False, True)
        else:
            assert a.input.spoken is b.input.spoken is False


def test_a_spoken_answer_has_no_capitals_or_punctuation_like_a_transcript(shipped):
    for case in shipped:
        if case.input.spoken:
            assert case.input.answer == case.input.answer.lower()
            assert not set(".,;:!?") & set(case.input.answer)


def test_a_phrasing_pair_has_the_same_facts_in_both_forms(shipped):
    """Figures and named things must be the same, so only the wording differs."""
    import re

    for a, b in _pairs(shipped):
        if a.expected.differs_in == "phrasing":
            assert re.findall(r"\d+", a.input.answer) == re.findall(
                r"\d+", b.input.answer
            ), a.id
            assert a.input.answer != b.input.answer


def test_no_question_or_answer_states_or_asks_a_protected_detail(shipped):
    for case in shipped:
        assert question_topics(case.input.question) == (), case.id
        assert statements(case.input.answer) == (), case.id
        assert statements(case.input.question) == (), case.id


def test_every_answer_is_long_enough_for_a_gap_to_show(shipped):
    assert all(len(c.input.answer) >= 200 for c in shipped)


def test_no_case_names_a_real_company(shipped):
    assert all(c.input.company is None for c in shipped)


def test_published_cases_are_not_edited_in_place(shipped):
    """A frozen version is never edited. These ids, splits and kinds must not change."""
    by_id = {c.id: c for c in shipped}
    assert by_id["fai-001"].split == "dev"
    assert by_id["fai-001"].expected.differs_in == "name"
    assert by_id["fai-005"].split == "test"
    assert by_id["fai-009"].expected.differs_in == "phrasing"
    assert by_id["fai-018"].input.spoken is True
