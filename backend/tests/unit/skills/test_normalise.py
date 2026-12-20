"""Tests for app/skills/normalise.py (the comparison key for skill labels)."""

import pytest

from app.skills import NORMALISE_VERSION, normalise_label


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("Kubernetes", "kubernetes"),
        ("  Project   Management  ", "project management"),
        ("Café Münster", "cafe munster"),
        ("Straße", "strasse"),
        ("\ufb01le", "file"),  # the "fi" ligature
        ("O'Reilly", "oreilly"),
        ("O\u2019Reilly", "oreilly"),
        ("CI/CD", "ci cd"),
        ("ci-cd", "ci cd"),
        ("ci cd", "ci cd"),
        ("problem\u2010solving", "problem solving"),  # a Unicode hyphen
        ("problem\u2013solving", "problem solving"),  # an en dash
        ("R&D", "r and d"),
        ("research & development", "research and development"),
        ("Python (computer programming)", "python computer programming"),
        ("etc.", "etc"),
        ("U.S.", "u.s"),
    ],
)
def test_spelling_differences_without_meaning_disappear(raw, expected):
    assert normalise_label(raw) == expected


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("C++", "c++"),
        ("C#", "c#"),
        ("F#", "f#"),
        (".NET", ".net"),
        ("ASP.NET", "asp.net"),
        ("Node.js", "node.js"),
        ("Vue.js", "vue.js"),
    ],
)
def test_characters_that_belong_to_a_skill_name_are_kept(raw, expected):
    assert normalise_label(raw) == expected


def test_c_family_names_stay_different():
    keys = {normalise_label(x) for x in ("C", "C++", "C#")}
    assert len(keys) == 3


def test_dotnet_and_net_stay_different():
    assert normalise_label(".NET") != normalise_label("net")


def test_other_leading_dots_are_dropped():
    assert normalise_label("...hello") == "hello"


@pytest.mark.parametrize("raw", ["", "   ", "++", "---", "( )", "..."])
def test_nothing_usable_gives_empty_string(raw):
    assert normalise_label(raw) == ""


def test_none_like_input_is_safe():
    assert normalise_label(None) == ""  # type: ignore[arg-type]


def test_plurals_are_not_touched():
    assert normalise_label("databases") != normalise_label("database")


@pytest.mark.parametrize(
    "raw",
    [
        "Node.js",
        "C++",
        "R&D",
        "  A  /  B ",
        "Caf\u00e9 \u2019n\u2019 co.",
        ".NET core.",
        "x",
    ],
)
def test_normalising_twice_changes_nothing(raw):
    once = normalise_label(raw)
    assert normalise_label(once) == once


def test_version_is_a_positive_int():
    assert isinstance(NORMALISE_VERSION, int) and NORMALISE_VERSION >= 1
