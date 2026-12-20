"""Role-family and seniority registry for Phase 9.

The data is in `roles.yaml`; the loader and lookups are in `roles.py`.
See docs/architecture/universal-interviews.md.
"""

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
    "RoleFamily",
    "RoleRegistry",
    "RoleRegistryError",
    "SeniorityLevel",
    "get_family",
    "get_level",
    "get_registry",
    "knowledge_filters",
    "list_families",
    "list_levels",
    "load_registry",
    "normalise_level",
    "resolve_family",
]
