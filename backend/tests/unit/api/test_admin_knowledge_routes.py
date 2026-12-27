"""Route-level tests for GET /api/admin/knowledge/coverage (Phase 9, task 15, step 3).

They go through the real app, so they see the sign-in, the admin check and what the
response model keeps. The knowledge store is replaced by a fake that answers from a list
of rows: no ChromaDB, Postgres, Redis or model is used.
"""

import threading

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.api.admin_routes import get_knowledge_store
from app.ingest.schema import INTERVIEW_COLLECTION, SCHEMA_VERSION
from app.main import app
from app.middleware.auth import get_current_user

URL = "/api/admin/knowledge/coverage"
FAR = 9_999_999_999


def chunk(doc, domain, content_type, expires=FAR):
    return {
        "doc_id": doc,
        "domain": domain,
        "content_type": content_type,
        "source_id": "src",
        "url": f"https://example.org/{doc}",
        "schema_version": SCHEMA_VERSION,
        "expires_at_ts": expires,
    }


def docs(domain, content_type, n):
    return [
        chunk(f"{domain}-{content_type}-{i}", domain, content_type) for i in range(n)
    ]


class FakeStore:
    def __init__(self, rows=(), collections=(INTERVIEW_COLLECTION,), fail=None):
        self.rows = list(rows)
        self.collections = list(collections)
        self.fail = fail
        self.calls = 0
        self.threads = set()

    def list_collections(self):
        self.threads.add(threading.get_ident())
        if self.fail:
            raise self.fail
        return self.collections

    def get_by_where(self, collection_name, where):
        self.calls += 1
        wanted = {}
        for condition in where["$and"]:
            ((key, value),) = condition.items()
            wanted[key] = value
        return [
            {"id": f"{m['doc_id']}:0", "metadata": m}
            for m in self.rows
            if m["domain"] == wanted["domain"]
            and m["content_type"] in wanted["content_type"]["$in"]
        ]


def sign_in(role):
    app.dependency_overrides[get_current_user] = lambda: {
        "id": "00000000-0000-0000-0000-000000000009",
        "email": f"{role}@example.com",
        "role": role,
    }


@pytest_asyncio.fixture
async def make_client():
    """A client for the real app. `use(store, role)` signs in and sets the store."""
    clients = []

    async def use(store=None, role="admin"):
        if role is None:
            app.dependency_overrides.pop(get_current_user, None)
        else:
            sign_in(role)
        app.dependency_overrides[get_knowledge_store] = lambda: store or FakeStore()
        ac = AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
        clients.append(ac)
        return ac

    try:
        yield use
    finally:
        for ac in clients:
            await ac.aclose()
        app.dependency_overrides.pop(get_current_user, None)
        app.dependency_overrides.pop(get_knowledge_store, None)


class TestCoverageRoute:
    @pytest.mark.asyncio
    async def test_an_admin_gets_the_matrix(self, make_client):
        rows = docs("healthcare", "behavioral_question", 2) + docs(
            "healthcare", "experience", 1
        )
        client = await make_client(FakeStore(rows))

        response = await client.get(URL)

        assert response.status_code == 200
        body = response.json()
        assert set(body) == {"summary", "families", "types", "cells", "gaps"}
        assert body["summary"]["recommended_cells"] == 76
        assert body["summary"]["minimum"] == 3
        assert len(body["cells"]) == 96
        cell = next(
            c
            for c in body["cells"]
            if (c["family"], c["type"]) == ("healthcare", "behavioral")
        )
        assert (cell["docs"], cell["status"], cell["recommended"]) == (3, "ok", True)

    @pytest.mark.asyncio
    async def test_it_is_the_same_data_as_the_command(self, make_client):
        from app.rag.coverage_report import collect_matrix, matrix_to_dict

        rows = docs("hr", "interview_question", 2) + docs("general", "experience", 1)
        client = await make_client(FakeStore(rows))

        body = (await client.get(URL)).json()

        assert body == matrix_to_dict(collect_matrix(FakeStore(rows), 1, 3))

    @pytest.mark.asyncio
    async def test_minimum_is_read_from_the_query(self, make_client):
        rows = docs("healthcare", "experience", 2)
        client = await make_client(FakeStore(rows))

        default = (await client.get(URL)).json()
        lowered = (await client.get(URL, params={"minimum": 2})).json()

        def status_of(body):
            return next(
                c["status"]
                for c in body["cells"]
                if (c["family"], c["type"]) == ("healthcare", "behavioral")
            )

        assert status_of(default) == "thin"
        assert status_of(lowered) == "ok"
        assert lowered["summary"]["minimum"] == 2

    @pytest.mark.asyncio
    @pytest.mark.parametrize("bad", ["0", "-1", "101", "x", "2.5"])
    async def test_a_bad_minimum_is_a_422(self, make_client, bad):
        client = await make_client()
        response = await client.get(URL, params={"minimum": bad})
        assert response.status_code == 422
        assert response.json()["detail"][0]["loc"] == ["query", "minimum"]

    @pytest.mark.asyncio
    @pytest.mark.parametrize("good", ["1", "100"])
    async def test_the_limits_of_minimum_are_allowed(self, make_client, good):
        client = await make_client()
        assert (await client.get(URL, params={"minimum": good})).status_code == 200

    @pytest.mark.asyncio
    async def test_gaps_are_listed_most_urgent_first(self, make_client):
        client = await make_client(FakeStore(docs("sales", "interview_question", 1)))
        gaps = (await client.get(URL)).json()["gaps"]
        assert gaps[0]["status"] == "gap"
        thin = [g for g in gaps if g["status"] == "thin"]
        assert thin and gaps.index(thin[0]) > 0
        assert {"family", "types", "content_types", "docs", "fallback_docs"} <= set(
            gaps[0]
        )

    @pytest.mark.asyncio
    async def test_an_empty_store_is_all_gaps(self, make_client):
        client = await make_client(FakeStore())
        summary = (await client.get(URL)).json()["summary"]
        assert (summary["gap"], summary["ok"], summary["counted_docs"]) == (76, 0, 0)

    @pytest.mark.asyncio
    async def test_expired_chunks_are_not_counted(self, make_client):
        rows = [chunk("old", "healthcare", "experience", expires=1)]
        client = await make_client(FakeStore(rows))

        summary = (await client.get(URL)).json()["summary"]

        assert (summary["counted_docs"], summary["expired_docs"]) == (0, 1)

    @pytest.mark.asyncio
    async def test_the_blocking_store_is_read_off_the_event_loop(self, make_client):
        store = FakeStore()
        client = await make_client(store)

        await client.get(URL)

        assert store.threads
        assert threading.get_ident() not in store.threads

    def test_the_response_shape_is_in_the_openapi_document(self):
        operation = app.openapi()["paths"][URL]["get"]
        ok = operation["responses"]["200"]["content"]["application/json"]["schema"]
        assert ok == {"$ref": "#/components/schemas/KnowledgeCoverageResponse"}
        cell = app.openapi()["components"]["schemas"]["CoverageCell"]
        assert cell["properties"]["status"]["enum"] == [
            "ok",
            "thin",
            "gap",
            "not_needed",
        ]


class TestWhoMayAsk:
    @pytest.mark.asyncio
    async def test_no_token_is_a_401(self, make_client):
        client = await make_client(role=None)
        response = await client.get(URL)
        assert response.status_code == 401

    @pytest.mark.asyncio
    @pytest.mark.parametrize("role", ["candidate", "recruiter"])
    async def test_other_roles_are_a_403(self, make_client, role):
        store = FakeStore(docs("hr", "experience", 3))
        client = await make_client(store, role=role)

        response = await client.get(URL)

        assert response.status_code == 403
        assert response.json() == {"detail": "Requires role: admin"}
        assert store.calls == 0

    @pytest.mark.asyncio
    async def test_the_role_is_checked_before_the_query(self, make_client):
        client = await make_client(role="candidate")
        response = await client.get(URL, params={"minimum": 0})
        assert response.status_code == 403

    @pytest.mark.asyncio
    async def test_only_get_is_allowed(self, make_client):
        client = await make_client()
        for method in ("post", "put", "delete", "patch"):
            response = await getattr(client, method)(URL)
            assert response.status_code == 405, method


class TestWhenTheStoreFails:
    @pytest.mark.asyncio
    async def test_a_missing_collection_is_a_503(self, make_client):
        client = await make_client(FakeStore(collections=[]))
        response = await client.get(URL)
        assert response.status_code == 503
        assert response.json() == {
            "detail": "The knowledge collection does not exist yet. "
            "Run the ingest command first."
        }

    @pytest.mark.asyncio
    async def test_an_unreachable_store_is_a_503_that_says_nothing_about_why(
        self, make_client
    ):
        store = FakeStore(
            fail=ConnectionError("cannot connect to chroma.internal:8001")
        )
        client = await make_client(store)

        response = await client.get(URL)

        assert response.status_code == 503
        assert response.json() == {"detail": "The knowledge store could not be read."}
        assert "chroma.internal" not in response.text


class TestOtherAdminRoutesAreUntouched:
    @pytest.mark.asyncio
    async def test_the_stubs_still_answer(self, make_client):
        client = await make_client()
        assert (await client.get("/api/admin/users")).json() == {"users": []}
        assert (await client.get("/api/admin/analytics")).json() == {"analytics": {}}
        deleted = await client.delete("/api/admin/users/abc")
        assert deleted.json() == {"message": "User abc deleted"}
