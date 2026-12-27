"""Nothing in the app acts on a hiring verdict (Phase 9, task 14, step 5).

A HIRE / CONSIDER / REJECT verdict is shown to a recruiter and that is all: it is not
stored, it does not move a candidate, and nothing sends a message because of it. These tests
make that a rule that fails loudly. If one fails because someone added a use of the verdict,
that is a decision to make on purpose: update Decision 14 in
docs/architecture/universal-interviews.md first, with a human step in front of the action.
"""

import ast
import re
from pathlib import Path

import pytest

from app.api.recruiter_routes import router
from app.graphs.recruiter_graph import RecruiterGraph
from tests.unit.agents._fakes import FakeChain, FakeMsg

pytestmark = pytest.mark.unit

BACKEND = Path(__file__).resolve().parents[3]
APP = BACKEND / "app"

# The only modules that may mention a verdict or ask for a recommendation.
ALLOWED = {
    "app/agents/recruiter/recommendation_agent.py",  # decides it
    "app/database/schemas.py",  # the response shape
    "app/graphs/recruiter_graph.py",  # asks for it and returns it
    "app/api/recruiter_routes.py",  # the one GET route
}
VERDICTS = {"HIRE", "CONSIDER", "REJECT"}
# Words for acting on a person that no model column or migration should carry.
ACTION_WORDS = re.compile(
    r"verdict|recommendation|shortlist|hire_decision|reject|auto_?hire", re.IGNORECASE
)


def _python_files(root: Path):
    return sorted(p for p in root.rglob("*.py") if "__pycache__" not in p.parts)


def _relative(path: Path) -> str:
    return path.relative_to(BACKEND).as_posix()


def _verdict_strings(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return [
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and node.value in VERDICTS
    ]


def _mentions_recommend(path: Path) -> bool:
    """A call to `.recommend(` / `.get_recommendation(` or an import of the agent."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr in {
            "recommend",
            "get_recommendation",
        }:
            return True
        if isinstance(node, ast.ImportFrom) and "recommendation_agent" in (
            node.module or ""
        ):
            return True
        if isinstance(node, ast.FunctionDef) and node.name == "get_recommendation":
            return True
    return False


class TestWhoCanSeeAVerdict:
    def test_the_word_hire_consider_or_reject_is_only_a_label_in_the_allowed_modules(
        self,
    ):
        found = {
            _relative(path): _verdict_strings(path)
            for path in _python_files(APP)
            if _verdict_strings(path)
        }
        assert set(found) <= ALLOWED, sorted(set(found) - ALLOWED)

    def test_the_scan_does_see_the_allowed_modules(self):
        """So that the test above cannot pass by looking at nothing."""
        found = {
            _relative(path) for path in _python_files(APP) if _verdict_strings(path)
        }
        assert "app/agents/recruiter/recommendation_agent.py" in found
        assert "app/database/schemas.py" in found

    def test_only_the_route_and_the_graph_ask_for_a_recommendation(self):
        users = {
            _relative(path) for path in _python_files(APP) if _mentions_recommend(path)
        }
        assert users <= ALLOWED, sorted(users - ALLOWED)
        assert "app/graphs/recruiter_graph.py" in users
        assert "app/api/recruiter_routes.py" in users

    def test_the_verdict_is_not_used_by_a_service_or_by_the_other_agents(self):
        for path in _python_files(APP / "services") + _python_files(APP / "agents"):
            if _relative(path) in ALLOWED:
                continue
            assert not _verdict_strings(path), path
            assert not _mentions_recommend(path), path


class TestNothingIsStoredOrSent:
    def test_no_database_column_holds_a_verdict_or_a_hiring_decision(self):
        tree = ast.parse((APP / "database" / "models.py").read_text(encoding="utf-8"))
        names = [
            target.id
            for node in ast.walk(tree)
            if isinstance(node, ast.Assign)
            for target in node.targets
            if isinstance(target, ast.Name)
        ]
        assert names, "the models were not read"
        assert [n for n in names if ACTION_WORDS.search(n)] == []

    def test_no_migration_adds_one_either(self):
        versions = BACKEND / "alembic" / "versions"
        if not versions.exists():
            pytest.skip("the migrations are not in this checkout")
        for path in _python_files(versions):
            text = path.read_text(encoding="utf-8")
            assert not ACTION_WORDS.search(text), path.name

    def test_the_recommendation_route_is_a_read_and_there_is_no_route_to_act_on_one(
        self,
    ):
        recommend = [
            route
            for route in router.routes
            if "recommend" in getattr(route, "path", "")
        ]
        assert len(recommend) == 1
        assert recommend[0].methods == {"GET"}
        acting = [
            route.path
            for route in router.routes
            if re.search(
                r"hire|reject|shortlist|decision|offer|verdict",
                getattr(route, "path", ""),
                re.IGNORECASE,
            )
        ]
        assert acting == []

    def test_no_route_that_changes_data_is_named_for_a_candidate_outcome(self):
        for route in router.routes:
            methods = getattr(route, "methods", set()) or set()
            if methods - {"GET", "HEAD", "OPTIONS"}:
                assert "recommend" not in route.path, route.path


class TestAskingForARecommendationOnlyReads:
    """The graph may read a job description and a candidate and nothing else."""

    class ReadOnlyService:
        def __init__(self):
            self.used: list[str] = []

        async def get_jd_data(self, jd_id, user_id):
            self.used.append("get_jd_data")
            return {
                "jd_id": jd_id,
                "title": "Backend Engineer",
                "parsed_data": {
                    "title": "Backend Engineer",
                    "skills_required": ["Python"],
                },
            }

        async def load_candidate(self, candidate_id):
            self.used.append("load_candidate")
            return {
                "candidate_id": candidate_id,
                "interview_score": 8.0,
                "resume_data": {"skills": ["Python"], "experience_years": 5},
            }

        def __getattr__(self, name):
            raise AssertionError(f"the service was asked to do more than read: {name}")

    class Embedder:
        def embed_batch(self, texts):
            return [[1.0, 0.0] for _ in texts]

    async def test_the_graph_only_reads_two_things(self, monkeypatch):
        monkeypatch.setenv("GROQ_API_KEY", "test-key")
        graph = RecruiterGraph()
        graph.service = self.ReadOnlyService()
        graph.matcher.embedder = self.Embedder()
        graph.recommender.chain = FakeChain(
            response=FakeMsg('{"reasoning": "ok", "strengths": [], "risks": []}')
        )

        result = await graph.get_recommendation("jd-1", "cand-1", "recruiter-1")

        assert result["recommendation"] in VERDICTS
        assert sorted(graph.service.used) == ["get_jd_data", "load_candidate"]
        assert result["decision_support_notice"]

    async def test_the_result_holds_no_action_to_take(self, monkeypatch):
        monkeypatch.setenv("GROQ_API_KEY", "test-key")
        graph = RecruiterGraph()
        graph.service = self.ReadOnlyService()
        graph.matcher.embedder = self.Embedder()
        graph.recommender.chain = FakeChain(
            response=FakeMsg('{"reasoning": "ok", "strengths": [], "risks": []}')
        )
        result = await graph.get_recommendation("jd-1", "cand-1", "recruiter-1")
        assert not [k for k in result if re.search(r"action|next_step|auto", k)]
