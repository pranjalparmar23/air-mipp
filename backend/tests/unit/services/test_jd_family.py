"""Tests for the role family of a job description (Phase 9, task 11, step 1)."""

import pytest

from app.registry.roles import FALLBACK_FAMILY
from app.services.jd_family import family_of_title, jd_family_id


class TestFamilyOfTitle:
    @pytest.mark.parametrize(
        "title, family",
        [
            ("Senior Backend Engineer", "software-engineering"),
            ("Staff Nurse", "healthcare"),
            ("Sales Manager", "sales"),
            ("Customer Support Executive", "support"),
            ("Teacher", "education"),
            ("Product Designer", "design"),
            ("senior backend @ amazon", "software-engineering"),
            ("  STAFF NURSE  ", "healthcare"),
        ],
    )
    def test_a_title_names_its_family(self, title, family):
        assert family_of_title(title) == family

    @pytest.mark.parametrize(
        "title", ["Business Analyst", "General Manager", "Untitled JD", "", "   "]
    )
    def test_no_match_is_none(self, title):
        assert family_of_title(title) is None

    @pytest.mark.parametrize("title", [None, 7, 1.5, True, ["Staff Nurse"], {"a": 1}])
    def test_text_only(self, title):
        assert family_of_title(title) is None


class TestJdFamilyId:
    def test_the_typed_title_is_used(self):
        assert jd_family_id("Staff Nurse", {"title": "Sales Manager"}) == "healthcare"

    def test_the_models_title_is_the_second_choice(self):
        assert jd_family_id("Untitled JD", {"title": "Sales Manager"}) == "sales"
        assert jd_family_id(None, {"title": "Sales Manager"}) == "sales"
        assert jd_family_id("", {"title": "Staff Nurse"}) == "healthcare"

    def test_the_models_title_is_used_when_the_typed_one_is_a_tie_or_no_match(self):
        assert jd_family_id("Business Analyst", {"title": "Teacher"}) == "education"

    def test_general_when_nothing_names_a_field(self):
        assert jd_family_id("Business Analyst", {"title": "General Manager"}) == (
            FALLBACK_FAMILY
        )
        assert jd_family_id(None, {}) == FALLBACK_FAMILY
        assert jd_family_id(None, None) == FALLBACK_FAMILY

    @pytest.mark.parametrize(
        "parsed", [None, [], "Staff Nurse", 5, {"title": None}, {"title": ["Nurse"]}]
    )
    def test_odd_parsed_data_never_raises(self, parsed):
        assert jd_family_id("Teacher", parsed) == "education"
        assert jd_family_id(None, parsed) == FALLBACK_FAMILY

    def test_it_always_returns_a_known_family_id(self):
        from app.registry.roles import get_family

        for stored, parsed in [
            ("Staff Nurse", None),
            (None, {"title": "Sales Manager"}),
            (None, None),
        ]:
            assert get_family(jd_family_id(stored, parsed)) is not None
