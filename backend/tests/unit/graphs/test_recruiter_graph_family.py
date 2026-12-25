"""The recruiter graph carries the JD's role family (Phase 9, task 11, step 1).

The service, matcher and ranker are replaced with fakes; only the family wiring is tested.
"""

import pytest

from app.graphs.recruiter_graph import RecruiterGraph


class FakeService:
    def __init__(self, jd):
        self.jd = jd
        self.pool = []

    async def get_jd_data(self, jd_id, user_id):
        return self.jd

    async def load_candidate_pool(self):
        return self.pool

    async def load_candidate(self, candidate_id):
        return {"candidate_id": candidate_id, "resume_data": {}}


class FakeMatcher:
    def __init__(self):
        self.calls: list[tuple[str, str | None]] = []

    async def compute_matches(self, resumes, jd, *, role_family=None):
        self.calls.append(("many", role_family))
        return [{"match_score": 50.0} for _ in resumes]

    async def compute_match(self, resume, jd, *, role_family=None):
        self.calls.append(("one", role_family))
        return {"match_score": 50.0}


def make_graph(monkeypatch, jd):
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    graph = RecruiterGraph()
    graph.service = FakeService(jd)
    graph.matcher = FakeMatcher()
    return graph


def jd_with(**extra):
    return {
        "jd_id": "j1",
        "title": "Staff Nurse",
        "parsed_data": {"skills_required": ["Triage"]},
        **extra,
    }


class TestRankingResult:
    async def test_the_family_of_the_jd_is_in_the_result(self, monkeypatch):
        graph = make_graph(monkeypatch, jd_with(role_family="healthcare"))
        graph.service.pool = [{"candidate_id": "c1", "resume_data": {}}]

        result = await graph.run_full_pipeline("j1", "u1")

        assert result["role_family"] == "healthcare"
        assert result["total_candidates"] == 1

    async def test_it_is_there_when_nobody_is_in_the_pool(self, monkeypatch):
        graph = make_graph(monkeypatch, jd_with(role_family="sales"))

        result = await graph.run_full_pipeline("j1", "u1")

        assert result["role_family"] == "sales"
        assert result["total_candidates"] == 0
        assert result["ranked_candidates"] == []

    @pytest.mark.parametrize("missing", [None, ""])
    async def test_no_family_from_the_service_is_general(self, monkeypatch, missing):
        graph = make_graph(monkeypatch, jd_with(role_family=missing))

        assert (await graph.run_full_pipeline("j1", "u1"))["role_family"] == "general"

    async def test_a_service_that_gives_no_family_key_is_general(self, monkeypatch):
        graph = make_graph(monkeypatch, jd_with())

        assert (await graph.run_full_pipeline("j1", "u1"))["role_family"] == "general"

    async def test_the_rest_of_the_result_is_unchanged(self, monkeypatch):
        graph = make_graph(monkeypatch, jd_with(role_family="healthcare"))
        graph.service.pool = [{"candidate_id": "c1", "resume_data": {}, "name": "Asha"}]

        result = await graph.run_full_pipeline("j1", "u1", top_n=5)

        assert set(result) == {
            "jd_id",
            "jd_title",
            "role_family",
            "total_candidates",
            "ranked_candidates",
        }
        assert result["jd_title"] == "Staff Nurse"
        assert result["ranked_candidates"][0]["candidate_id"] == "c1"
        assert result["ranked_candidates"][0]["rank"] == 1


class TestFamilyReachesTheMatcher:
    async def test_ranking_scores_with_the_family_of_the_jd(self, monkeypatch):
        graph = make_graph(monkeypatch, jd_with(role_family="healthcare"))
        graph.service.pool = [{"candidate_id": "c1", "resume_data": {}}]

        await graph.run_full_pipeline("j1", "u1")

        assert graph.matcher.calls == [("many", "healthcare")]

    async def test_one_candidate_is_scored_with_the_family_of_the_jd(self, monkeypatch):
        graph = make_graph(monkeypatch, jd_with(role_family="sales"))

        jd, candidate, match = await graph._pair("j1", "c1", "u1")

        assert graph.matcher.calls == [("one", "sales")]
        assert jd["role_family"] == "sales"
        assert match == {"match_score": 50.0}

    async def test_a_jd_with_no_family_scores_with_none_or_general(self, monkeypatch):
        graph = make_graph(monkeypatch, jd_with())
        graph.service.pool = [{"candidate_id": "c1", "resume_data": {}}]

        await graph.run_full_pipeline("j1", "u1")

        assert graph.matcher.calls == [("many", "general")]
