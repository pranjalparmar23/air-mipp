"""JDService hands the role family to the analyzer (Phase 9, task 11, step 1).

The analyzer and the database insert are replaced, so only the choice is tested.
"""

import pytest

from app.services.jd_service import JDService

JD_TEXT = "We are hiring. Responsibilities include patient care and charting."


class SpyAnalyzer:
    """Records exactly how it was called, so a missing keyword can be told from None."""

    def __init__(self):
        self.calls: list[tuple[tuple, dict]] = []

    async def analyze(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        return {"title": "Parsed Title", "skills_required": ["Triage"]}


@pytest.fixture
def service(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    svc = JDService()
    svc.analyzer = SpyAnalyzer()
    svc.saved: list[dict] = []

    async def persist(**kwargs):
        svc.saved.append(kwargs)
        return "jd-1"

    svc._persist = persist
    return svc


class TestFamilyForTheAnalyzer:
    async def test_a_typed_title_that_names_a_field_adds_the_family(self, service):
        await service.create_from_text(
            title="Staff Nurse", raw_text=JD_TEXT, user_id="u1"
        )

        assert service.analyzer.calls == [((JD_TEXT,), {"role_family": "healthcare"})]

    async def test_a_title_with_other_words_still_names_the_field(self, service):
        await service.create_from_text(
            title="Senior Backend @ Amazon", raw_text=JD_TEXT, user_id="u1"
        )

        assert service.analyzer.calls[0][1] == {"role_family": "software-engineering"}

    @pytest.mark.parametrize("title", ["", "   ", "Business Analyst", "Untitled JD"])
    async def test_no_title_or_no_match_runs_the_analyzer_as_before(
        self, service, title
    ):
        await service.create_from_text(title=title, raw_text=JD_TEXT, user_id="u1")

        # Called with the text only, not even a role_family=None keyword
        assert service.analyzer.calls == [((JD_TEXT,), {})]


class TestWhatIsSaved:
    async def test_the_parsed_data_is_unchanged_and_has_no_family_key(self, service):
        result = await service.create_from_text(
            title="Staff Nurse", raw_text=JD_TEXT, user_id="u1"
        )

        assert result["parsed_data"] == {
            "title": "Parsed Title",
            "skills_required": ["Triage"],
        }
        assert "role_family" not in service.saved[0]["parsed_data"]
        assert result["jd_id"] == "jd-1"
        assert result["parse_error"] is False

    async def test_the_typed_title_is_still_what_is_stored(self, service):
        await service.create_from_text(
            title="  Staff Nurse ", raw_text=JD_TEXT, user_id="u1"
        )

        assert service.saved[0]["title"] == "Staff Nurse"

    async def test_an_empty_title_still_takes_the_models(self, service):
        await service.create_from_text(title="", raw_text=JD_TEXT, user_id="u1")

        assert service.saved[0]["title"] == "Parsed Title"

    async def test_empty_text_is_still_refused_before_any_analysis(self, service):
        from fastapi import HTTPException

        with pytest.raises(HTTPException) as caught:
            await service.create_from_text(
                title="Staff Nurse", raw_text="  ", user_id="u1"
            )

        assert caught.value.status_code == 400
        assert service.analyzer.calls == []
