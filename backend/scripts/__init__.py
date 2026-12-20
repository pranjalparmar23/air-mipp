"""Skills taxonomy for Phase 9: one canonical id per skill.

`normalise.py` holds the text rules shared by the offline builder
(`scripts/build_skills_taxonomy.py`) and the runtime lookups. `taxonomy.py` loads the
extract (`data/skills.v1.json`) and the reviewed `aliases.yaml`, and maps a phrase to
one skill or to no skill. See docs/architecture/universal-interviews.md (Decision 2).
"""

from app.skills.normalise import NORMALISE_VERSION, normalise_label
from app.skills.taxonomy import (
    Resolution,
    Skill,
    SkillTaxonomyError,
    Taxonomy,
    get_taxonomy,
    load_taxonomy,
    lookup_skill,
    map_skills,
    resolve_skill,
)

__all__ = [
    "NORMALISE_VERSION",
    "Resolution",
    "Skill",
    "SkillTaxonomyError",
    "Taxonomy",
    "get_taxonomy",
    "load_taxonomy",
    "lookup_skill",
    "map_skills",
    "normalise_label",
    "resolve_skill",
]
