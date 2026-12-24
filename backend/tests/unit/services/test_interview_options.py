"""Tests for what the set-up screen offers (Phase 9, task 8, step 2).

The point of `build_options` is that the screen offers exactly what `POST /interview/start`
accepts. The main tests here therefore do not look at a list of names: they take every
choice that is offered and start a config with it, and they take the choices that are
refused and check that they are not offered.
"""

import json

import pytest

from app.registry.interview_types import list_interview_types
from app.registry.roles import list_families, list_levels
from app.services import interview_options
from app.services.interview_config import (
    SUPPORTED_LANGUAGES,
    InterviewConfigError,
    build_config,
    default_config,
)
from app.services.interview_options import (
    LANGUAGE_LABELS,
    build_options,
    suggest_for_role,
)

TYPES_THAT_CANNOT_RUN = ("group-discussion", "presentation", "aptitude")


@pytest.fixture(scope="module")
def options():
    return build_options()


def ids(items):
    return [item["id"] for item in items]


class TestShape:
    def test_it_has_the_five_parts(self, options):
        assert set(options) == {
            "families",
            "levels",
            "interview_types",
            "languages",
            "defaults",
        }

    def test_it_is_plain_data(self, options):
        assert json.loads(json.dumps(options)) == options

    def test_each_call_gives_new_data(self):
        first = build_options()
        first["families"].pop()
        first["interview_types"][0]["focus"].append("changed")
        first["interview_types"][0]["questions"]["maximum"] = 99
        first["languages"].clear()
        first["defaults"]["level"] = "executive"

        assert build_options() == build_options()
        again = build_options()
        assert len(again["families"]) == len(list_families())
        assert again["interview_types"][0]["questions"]["maximum"] != 99
        assert "changed" not in again["interview_types"][0]["focus"]
        assert again["languages"]
        assert again["defaults"]["level"] == "mid"


class TestFamilies:
    def test_they_are_the_selectable_families_in_order(self, options):
        assert ids(options["families"]) == [f.id for f in list_families()]

    def test_the_hidden_general_family_is_not_offered(self, options):
        assert "general" not in ids(options["families"])

    def test_each_one_says_what_the_screen_needs(self, options):
        for family in options["families"]:
            assert set(family) == {
                "id",
                "label",
                "track",
                "description",
                "example_roles",
            }
            assert family["label"].strip()
            assert family["description"].strip()
            assert family["track"] in ("technical", "non_technical")
            assert family["example_roles"]
            assert all(isinstance(r, str) and r for r in family["example_roles"])

    def test_the_matching_words_are_not_sent(self, options):
        for family in options["families"]:
            assert "keywords" not in family

    def test_both_tracks_are_offered(self, options):
        assert {f["track"] for f in options["families"]} == {
            "technical",
            "non_technical",
        }

    def test_the_example_roles_are_those_of_the_registry(self, options):
        first = list_families()[0]
        assert options["families"][0]["example_roles"] == list(first.example_roles)


class TestLevels:
    def test_they_are_the_six_levels_in_order(self, options):
        assert ids(options["levels"]) == [
            "intern",
            "entry",
            "mid",
            "senior",
            "lead",
            "executive",
        ]

    def test_each_one_has_its_label_and_years(self, options):
        for shown, level in zip(options["levels"], list_levels()):
            assert shown == {
                "id": level.id,
                "label": level.label,
                "years_min": level.years_min,
                "years_max": level.years_max,
            }

    def test_the_top_level_has_no_upper_limit(self, options):
        assert options["levels"][-1]["years_max"] is None

    def test_the_years_do_not_go_down(self, options):
        starts = [level["years_min"] for level in options["levels"]]
        assert starts == sorted(starts)


class TestInterviewTypes:
    def test_they_are_the_selectable_types_in_order(self, options):
        assert ids(options["interview_types"]) == [t.id for t in list_interview_types()]
        assert len(options["interview_types"]) == 8

    @pytest.mark.parametrize("hidden", TYPES_THAT_CANNOT_RUN + ("general",))
    def test_a_type_that_cannot_be_chosen_is_not_offered(self, options, hidden):
        assert hidden not in ids(options["interview_types"])

    def test_each_one_says_what_the_screen_needs(self, options):
        for item in options["interview_types"]:
            assert set(item) == {
                "id",
                "label",
                "description",
                "delivery",
                "focus",
                "minutes",
                "questions",
                "recommended_families",
                "recommended_levels",
            }
            assert item["label"].strip() and item["description"].strip()
            assert item["delivery"] in ("conversation", "panel")
            assert item["focus"] and all(item["focus"])
            assert item["minutes"] > 0
            assert set(item["questions"]) == {"minimum", "default", "maximum"}

    def test_the_sizes_are_in_order(self, options):
        for item in options["interview_types"]:
            size = item["questions"]
            assert 1 <= size["minimum"] <= size["default"] <= size["maximum"]

    def test_the_sizes_are_those_of_the_registry(self, options):
        for shown, item in zip(options["interview_types"], list_interview_types()):
            assert shown["questions"] == {
                "minimum": item.questions.minimum,
                "default": item.questions.default,
                "maximum": item.questions.maximum,
            }
            assert shown["minutes"] == item.minutes

    def test_the_advice_names_only_choices_that_are_offered(self, options):
        families = set(ids(options["families"]))
        levels = set(ids(options["levels"]))
        for item in options["interview_types"]:
            assert item["recommended_families"]
            assert item["recommended_levels"]
            assert set(item["recommended_families"]) <= families
            assert set(item["recommended_levels"]) <= levels

    def test_the_advice_is_not_the_same_for_every_type(self, options):
        families = {
            tuple(item["recommended_families"]) for item in options["interview_types"]
        }
        levels = {
            tuple(item["recommended_levels"]) for item in options["interview_types"]
        }
        assert len(families) > 1
        assert len(levels) > 1

    def test_the_two_panel_types_are_marked_as_panels(self, options):
        panels = [
            i["id"] for i in options["interview_types"] if i["delivery"] == "panel"
        ]
        assert panels == ["panel", "board"]


class TestWhatTheStartRequestAccepts:
    """Everything that is offered can be chosen, and the other way round."""

    def test_every_family_can_be_chosen(self, options):
        for family in options["families"]:
            assert build_config(role_family=family["id"]).family.id == family["id"]

    def test_every_level_can_be_chosen(self, options):
        for level in options["levels"]:
            assert build_config(level=level["id"]).level_info.id == level["id"]

    def test_every_type_can_be_chosen_at_each_end_of_its_size(self, options):
        for item in options["interview_types"]:
            size = item["questions"]
            for count in (size["minimum"], size["default"], size["maximum"]):
                config = build_config(interview_type=item["id"], max_questions=count)
                assert config.type_info.id == item["id"]
                assert config.max_questions == count
                assert config.minutes == item["minutes"]

    def test_one_question_outside_the_size_is_refused(self, options):
        for item in options["interview_types"]:
            size = item["questions"]
            for count in (size["minimum"] - 1, size["maximum"] + 1):
                with pytest.raises(InterviewConfigError):
                    build_config(interview_type=item["id"], max_questions=count)

    def test_every_type_that_is_not_offered_is_refused(self):
        for hidden in TYPES_THAT_CANNOT_RUN:
            with pytest.raises(InterviewConfigError):
                build_config(interview_type=hidden)

    def test_every_language_can_be_chosen(self, options):
        for language in options["languages"]:
            assert build_config(language=language["id"]).language == language["id"]

    def test_a_default_with_nothing_chosen_is_the_default_config(self, options):
        assert options["defaults"] == default_config().describe()
        assert options["defaults"] == build_config().describe()


class TestLanguages:
    def test_they_are_the_supported_languages(self, options):
        assert ids(options["languages"]) == list(SUPPORTED_LANGUAGES)

    def test_english_is_called_english(self, options):
        assert options["languages"] == [{"id": "en", "label": "English"}]

    def test_every_supported_language_has_a_name_of_its_own(self):
        """Adding a language to the config must also say what to call it."""
        for code in SUPPORTED_LANGUAGES:
            assert LANGUAGE_LABELS.get(code, code) != code, code

    def test_a_language_with_no_name_is_shown_by_its_code(self, monkeypatch):
        monkeypatch.setattr(interview_options, "SUPPORTED_LANGUAGES", ("en", "xx"))

        assert build_options()["languages"][-1] == {"id": "xx", "label": "xx"}


class TestDefaults:
    def test_nothing_chosen_is_the_mixed_interview_of_six_questions(self, options):
        assert options["defaults"] == {
            "role_family": "general",
            "role_family_label": "General",
            "level": "mid",
            "level_label": "Mid level",
            "interview_type": "general",
            "interview_type_label": "Mixed mock interview",
            "max_questions": 6,
            "minutes": 30,
            "language": "en",
            "voice": False,
        }

    def test_the_default_family_and_type_are_not_in_the_lists(self, options):
        """They mean "no choice": the screen leaves the field out of the request."""
        assert options["defaults"]["role_family"] not in ids(options["families"])
        assert options["defaults"]["interview_type"] not in ids(
            options["interview_types"]
        )


class TestItReadsTheRegistries:
    def test_a_family_that_is_no_longer_listed_is_no_longer_offered(self, monkeypatch):
        monkeypatch.setattr(
            interview_options, "list_families", lambda: list_families()[:2]
        )

        assert len(build_options()["families"]) == 2

    def test_a_type_that_is_no_longer_listed_is_no_longer_offered(self, monkeypatch):
        monkeypatch.setattr(
            interview_options,
            "list_interview_types",
            lambda: list_interview_types()[:3],
        )

        assert len(build_options()["interview_types"]) == 3

    def test_a_level_that_is_no_longer_listed_is_no_longer_offered(self, monkeypatch):
        monkeypatch.setattr(interview_options, "list_levels", lambda: list_levels()[:4])

        assert len(build_options()["levels"]) == 4


class TestSuggest:
    @pytest.mark.parametrize(
        ("text", "family", "level"),
        [
            ("Sr Sales Manager", "sales", "senior"),
            ("Senior Backend Engineer", "software-engineering", "senior"),
            ("fresher accountant", "finance", "entry"),
            ("VP of Finance", "finance", "executive"),
            ("head of marketing", "marketing", "executive"),
            ("Teacher", "education", None),
            ("nurse", "healthcare", None),
            ("intern", None, "intern"),
            ("Junior Accountant", "finance", "entry"),
        ],
    )
    def test_it_finds_what_the_text_says(self, text, family, level):
        got = suggest_for_role(text)

        assert (got["role_family"] or {}).get("id") == family
        assert (got["level"] or {}).get("id") == level

    @pytest.mark.parametrize(
        "text", [None, "", "   ", "\n", "xyzzy", "Business Analyst"]
    )
    def test_it_says_nothing_when_the_text_does_not_say(self, text):
        assert suggest_for_role(text) == {"role_family": None, "level": None}

    def test_a_suggestion_has_an_id_and_a_label_from_the_registry(self):
        got = suggest_for_role("Sr Sales Manager")

        assert got["role_family"] == {
            "id": "sales",
            "label": "Sales and business development",
        }
        assert got["level"] == {"id": "senior", "label": "Senior"}

    def test_a_suggested_choice_can_be_chosen(self):
        for text in (
            "Sr Sales Manager",
            "fresher accountant",
            "VP of Finance",
            "nurse",
        ):
            got = suggest_for_role(text)
            config = build_config(
                role_family=(got["role_family"] or {}).get("id"),
                level=(got["level"] or {}).get("id"),
            )
            if got["role_family"]:
                assert config.family.id == got["role_family"]["id"]
            if got["level"]:
                assert config.level_info.id == got["level"]["id"]

    def test_the_answer_has_exactly_the_two_parts(self):
        assert set(suggest_for_role("Sr Sales Manager")) == {"role_family", "level"}

    def test_the_hidden_general_family_is_never_suggested(self):
        for text in ("general", "General", "anything", "mixed"):
            assert (suggest_for_role(text)["role_family"] or {}).get("id") != "general"

    def test_it_reads_staff_as_lead_like_the_registry(self):
        """Known (open item P9-25): the level words of the registry read "staff" as a
        level, so a Staff Nurse is suggested as lead. When the registry is fixed, this
        test is the one to change."""
        assert suggest_for_role("Staff Nurse")["level"]["id"] == "lead"
