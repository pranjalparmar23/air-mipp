"""Role-family hint for the prompts (Phase 9, task 3).

A prompt written for any role cannot know what field the role is in. When the role
family is known, `with_family_hint` adds a short block just before the part of the
prompt that holds the inputs. The block is built from the registry (the family's label,
description and example roles), so there is no second list to keep up to date.

With no family, or one the registry does not know, the prompt is returned unchanged:
a caller that passes nothing gets exactly the text it had before.

Each prompt module names its own insertion point (`HINT_BEFORE`), a heading or line that
appears exactly once in that prompt. If a later edit removes or repeats it,
`with_family_hint` raises instead of putting the hint in the wrong place.
"""

from app.registry import get_family

HEADING = "## Role context"

_TRACK_LINES = {
    "technical": (
        "Skills here are mostly tools, languages, platforms and methods. Read the "
        "inputs in that light."
    ),
    "non_technical": (
        "Skills here are often practical, interpersonal, regulatory or domain skills, "
        "including licences and certifications, as well as tools. Do not expect a "
        "software stack."
    ),
}


def _escape(text: str) -> str:
    """Double the braces so ChatPromptTemplate keeps them as literal text."""
    return text.replace("{", "{{").replace("}", "}}")


def family_hint(role_family: str | None) -> str:
    """The hint block for a family id, or "" when there is none to give.

    The fallback family ("general") gives no hint: it says nothing about the field.
    """
    family = get_family(role_family)
    if family is None or not family.selectable:
        return ""
    lines = [
        HEADING,
        "",
        f"This role is in the {family.label} family: {family.description}",
    ]
    if family.example_roles:
        lines.append(f"Example roles: {', '.join(family.example_roles)}.")
    track_line = _TRACK_LINES.get(family.track)
    if track_line:
        lines.append(track_line)
    return _escape("\n".join(lines))


def with_family_hint(prompt: str, role_family: str | None, *, before: str) -> str:
    """`prompt` with the family's hint inserted in front of the text `before`.

    `before` must occur exactly once in the prompt, whether or not a hint is added, so a
    broken insertion point is found on every call and not only for some users.
    """
    if prompt.count(before) != 1:
        raise ValueError(
            f"the hint insertion point {before!r} must appear exactly once in the "
            f"prompt (found {prompt.count(before)})"
        )
    hint = family_hint(role_family)
    if not hint:
        return prompt
    return prompt.replace(before, f"{hint}\n\n{before}", 1)
