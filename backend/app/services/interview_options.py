"""What the interview set-up screen offers (Phase 9, task 8).

Two small functions, no model, no database and no state, so they can be called as often as
the screen likes:

  build_options()          every choice the start request accepts, with its names and the
                           advice that goes with it: the role families, the levels, the
                           interview types, the languages and the default set-up
  suggest_for_role(text)   the family and level a typed role most likely means

Both read the registries (`roles.yaml`, `interview_types.yaml`) and the checks of
`interview_config.py`, so the screen shows exactly what `POST /interview/start` will take
and nothing else: a family or type that cannot be chosen is never listed, and adding one to
a registry shows it on the screen with no change here. The choices are ids and labels, the
same ones `config` returns after an interview has started.

A recommendation is advice, never a block (Decision 4): every type is listed for every
family and level, and `recommended_families` and `recommended_levels` only say which fit.
"""

from typing import Any

from app.registry.interview_types import InterviewType, list_interview_types
from app.registry.roles import (
    RoleFamily,
    SeniorityLevel,
    list_families,
    list_levels,
    normalise_level,
    resolve_family,
)
from app.services.interview_config import SUPPORTED_LANGUAGES, default_config

# What to call each language on the screen. A language added to SUPPORTED_LANGUAGES needs a
# name here; a test fails until it has one.
LANGUAGE_LABELS: dict[str, str] = {"en": "English"}


def build_options() -> dict[str, Any]:
    """Every choice of the set-up, as plain data for the API."""
    return {
        "families": [_family(item) for item in list_families()],
        "levels": [_level(item) for item in list_levels()],
        "interview_types": [_interview_type(item) for item in list_interview_types()],
        "languages": [
            {"id": code, "label": LANGUAGE_LABELS.get(code, code)}
            for code in SUPPORTED_LANGUAGES
        ],
        "defaults": default_config().describe(),
    }


def suggest_for_role(text: str | None) -> dict[str, Any]:
    """The family and the level that a typed role most likely means, each `None` when the
    text does not say. "Sr Sales Manager" gives sales and senior; "Business Analyst" gives
    neither, because it fits more than one family. Never a guess: the registry answers only
    when exactly one family or level matches the best phrase.

    This is advice for the screen to pre-fill, which the person can change. The level reads
    words such as "staff" and "executive" the way the registry does, so "Staff Nurse" gives
    lead (open item P9-25 in docs/architecture/universal-interviews.md)."""
    family = resolve_family(text)
    level = normalise_level(text)
    return {
        "role_family": None if family is None else _choice(family.id, family.label),
        "level": None if level is None else _choice(level.id, level.label),
    }


def _choice(item_id: str, label: str) -> dict[str, str]:
    return {"id": item_id, "label": label}


def _family(family: RoleFamily) -> dict[str, Any]:
    return {
        "id": family.id,
        "label": family.label,
        "track": family.track,
        "description": family.description,
        "example_roles": list(family.example_roles),
    }


def _level(level: SeniorityLevel) -> dict[str, Any]:
    return {
        "id": level.id,
        "label": level.label,
        "years_min": level.years_min,
        "years_max": level.years_max,
    }


def _interview_type(item: InterviewType) -> dict[str, Any]:
    return {
        "id": item.id,
        "label": item.label,
        "description": item.description,
        "delivery": item.delivery,
        "focus": list(item.focus),
        "minutes": item.minutes,
        "questions": {
            "minimum": item.questions.minimum,
            "default": item.questions.default,
            "maximum": item.questions.maximum,
        },
        "recommended_families": list(item.recommended_families),
        "recommended_levels": list(item.recommended_levels),
    }
