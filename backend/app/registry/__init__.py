"""Role-family, seniority, interview-type and rubric registries for Phase 9.

The data is in `roles.yaml`, `interview_types.yaml` and the rubric files in
`app/llm/rubrics/`; the loaders and lookups are in `roles.py`, `interview_types.py` and
`rubrics.py`.
See docs/architecture/universal-interviews.md.
"""

from app.registry.interview_types import (
    FALLBACK_TYPE,
    InterviewType,
    InterviewTypeRegistry,
    InterviewTypeRegistryError,
    QuestionRange,
    content_types_for,
    get_interview_type,
    get_interview_types,
    list_interview_types,
    load_interview_types,
    resolve_interview_type,
)
from app.registry.roles import (
    FALLBACK_FAMILY,
    RoleFamily,
    RoleRegistry,
    RoleRegistryError,
    SeniorityLevel,
    get_family,
    get_level,
    get_registry,
    knowledge_filters,
    list_families,
    list_levels,
    load_registry,
    normalise_level,
    resolve_family,
)
from app.registry.rubrics import (
    BANDS,
    FALLBACK_RUBRIC,
    Dimension,
    Rubric,
    RubricRegistry,
    RubricRegistryError,
    get_rubric,
    get_rubrics,
    load_rubrics,
    types_without_rubric,
)

__all__ = [
    "BANDS",
    "FALLBACK_RUBRIC",
    "Dimension",
    "FALLBACK_FAMILY",
    "FALLBACK_TYPE",
    "InterviewType",
    "InterviewTypeRegistry",
    "InterviewTypeRegistryError",
    "QuestionRange",
    "RoleFamily",
    "RoleRegistry",
    "RoleRegistryError",
    "Rubric",
    "RubricRegistry",
    "RubricRegistryError",
    "SeniorityLevel",
    "content_types_for",
    "get_family",
    "get_interview_type",
    "get_interview_types",
    "get_level",
    "get_registry",
    "get_rubric",
    "get_rubrics",
    "knowledge_filters",
    "list_families",
    "list_interview_types",
    "list_levels",
    "load_interview_types",
    "load_registry",
    "load_rubrics",
    "normalise_level",
    "resolve_family",
    "resolve_interview_type",
    "types_without_rubric",
]
