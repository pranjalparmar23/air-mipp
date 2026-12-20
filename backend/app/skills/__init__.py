"""Skills taxonomy for Phase 9: one canonical id per skill.

`normalise.py` holds the text rules shared by the offline builder
(`scripts/build_skills_taxonomy.py`) and the runtime lookups. The extract itself and
its loader come in the next step of task 2. See docs/architecture/universal-interviews.md.
"""

from app.skills.normalise import NORMALISE_VERSION, normalise_label

__all__ = ["NORMALISE_VERSION", "normalise_label"]
