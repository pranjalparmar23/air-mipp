"""The role family of a job description (Phase 9, task 11).

The recruiter side needs to know which field a JD is in, so that matching,
interview questions and the recommendation can take the field into account. The
family is worked out from the JD's title with the registry (`resolve_family`) and is
**not stored**: it is cheap, it never calls a model, and a JD saved before this task
or a keyword added to the registry later gets the right family without a migration.

Two titles can be known for a JD: the one the user typed when saving it, and the one
the model read from the text. The typed one wins, because the person chose it. If it
names no family, or two equally well, the model's title is tried. If that fails too the
family is `general`, which adds no hint and changes nothing.
"""

from typing import Any

from app.registry.roles import FALLBACK_FAMILY, resolve_family


def family_of_title(title: Any) -> str | None:
    """The id of the family a title names, or None for no match, a tie, or not text."""
    if not isinstance(title, str):
        return None
    family = resolve_family(title)
    return family.id if family is not None else None


def jd_family_id(stored_title: Any, parsed_data: Any) -> str:
    """The family id of a JD. Always an id; `general` when no title names a field."""
    parsed_title = parsed_data.get("title") if isinstance(parsed_data, dict) else None
    return (
        family_of_title(stored_title)
        or family_of_title(parsed_title)
        or FALLBACK_FAMILY
    )
