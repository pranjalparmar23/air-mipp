"""Role-family, seniority and interview-type registries for Phase 9.

The data is in `roles.yaml` and `interview_types.yaml`; the loaders and lookups are in
`roles.py` and `interview_types.py`.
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

__all__ = [
    "FALLBACK_FAMILY",
    "FALLBACK_TYPE",
    "InterviewType",
    "InterviewTypeRegistry",
    "InterviewTypeRegistryError",
    "QuestionRange",
    "RoleFamily",
    "RoleRegistry",
    "RoleRegistryError",
    "SeniorityLevel",
    "content_types_for",
    "get_family",
    "get_interview_type",
    "get_interview_types",
    "get_level",
    "get_registry",
    "knowledge_filters",
    "list_families",
    "list_interview_types",
    "list_levels",
    "load_interview_types",
    "load_registry",
    "normalise_level",
    "resolve_family",
    "resolve_interview_type",
]
