import asyncio
import logging
import time

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.database.schemas import KnowledgeCoverageResponse
from app.middleware.auth import require_role
from app.rag.coverage import MIN_DOCS_PER_CELL
from app.rag.coverage_report import KnowledgeStoreError, collect_matrix, matrix_to_dict

logger = logging.getLogger(__name__)

router = APIRouter()


def get_knowledge_store():
    """The store the knowledge is read from. A dependency so a test can replace it."""
    from app.rag.vector_store import VectorStore

    return VectorStore


@router.get("/users")
async def list_users(current_user=Depends(require_role("admin"))):
    return {"users": []}


@router.get("/analytics")
async def get_analytics(current_user=Depends(require_role("admin"))):
    return {"analytics": {}}


@router.get("/knowledge/coverage", response_model=KnowledgeCoverageResponse)
async def get_knowledge_coverage(
    minimum: int = Query(MIN_DOCS_PER_CELL, ge=1, le=100),
    current_user=Depends(require_role("admin")),
    store=Depends(get_knowledge_store),
):
    """How many sourced documents each role family and interview type has.

    Reads the metadata of the stored knowledge and counts distinct documents per cell
    (Phase 9, task 15). Read only. The store's calls are blocking, so they run in a
    thread.
    """
    try:
        matrix = await asyncio.to_thread(
            collect_matrix, store, int(time.time()), minimum
        )
    except KnowledgeStoreError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The knowledge collection does not exist yet. "
            "Run the ingest command first.",
        ) from None
    except Exception:
        logger.exception("Could not read the knowledge coverage")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The knowledge store could not be read.",
        ) from None
    return matrix_to_dict(matrix)


@router.delete("/users/{user_id}")
async def delete_user(user_id: str, current_user=Depends(require_role("admin"))):
    return {"message": f"User {user_id} deleted"}
