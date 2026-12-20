"""One rule for turning a skill label into a comparison key.

The offline builder and the runtime lookups must use exactly the same rule, or a
label that was matched at build time would not be found at run time. That is why it
lives here, in one place. If a rule changes, raise `NORMALISE_VERSION`: the extract
records the version it was built with, so a stale extract can be detected.

The rule is deliberately plain. It makes spelling differences that carry no meaning
disappear (case, accents, dashes, slashes, apostrophes) and nothing else. It does not
stem words, drop plurals or guess: "databases" and "database" stay different keys.
Those matches come from the alias file, which a person reviews.

Characters that are part of a skill name are kept: `c++`, `c#`, `node.js`, `.net`.
"""

import re
import unicodedata

NORMALISE_VERSION = 1

# Apostrophes and similar marks are removed, so "o'reilly" and "oreilly" match.
_DROPPED = re.compile("['\u2018\u2019`\u00b4]")
# What may stay inside a token besides letters and digits.
_KEPT_SYMBOLS = "+#."
_LEADING_DOT_NAME = re.compile(r"^\.[^\W_]+$")


def normalise_label(text: str) -> str:
    """Return the comparison key for a skill label ("" if nothing usable is left).

    Steps, in order:
      1. Unicode compatibility form, accents removed, lower case.
      2. Apostrophes removed. "&" becomes the word "and".
      3. Every other character that is not a letter, a digit, "+", "#" or "."
         becomes a space (so "ci/cd", "ci-cd" and "ci cd" are the same key).
      4. Trailing dots are cut from each word ("etc." becomes "etc"), and so are
         leading dots, except in names such as ".net".
      5. Words with no letter or digit are dropped, and spaces are collapsed.

    The function is idempotent: `normalise_label(normalise_label(x)) == normalise_label(x)`.
    """
    if not text:
        return ""
    decomposed = unicodedata.normalize("NFKD", text)
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    lowered = stripped.casefold()
    lowered = _DROPPED.sub("", lowered).replace("&", " and ")
    spaced = "".join(
        ch if (ch.isalnum() or ch in _KEPT_SYMBOLS) else " " for ch in lowered
    )
    words = []
    for word in spaced.split():
        word = word.rstrip(".")
        if word.startswith(".") and not _LEADING_DOT_NAME.match(word):
            word = word.lstrip(".")
        if any(ch.isalnum() for ch in word):
            words.append(word)
    return " ".join(words)
