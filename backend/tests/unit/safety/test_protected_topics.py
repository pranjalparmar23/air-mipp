"""Tests for the protected-topics loader and checks (Phase 9, task 14).

These use small topics built in memory, so they test the code and not the shipped list
(that is `test_shipped_protected_topics.py`). Bad data must be refused with a message that
names the problem. No network, no model, no database.
"""

import copy

import pytest

from app.safety.protected_topics import (
    DEFAULT_TOPICS_PATH,
    ProtectedTopicsError,
    build_protected_topics,
    get_protected_topics,
    load_protected_topics,
    normalise_question,
)

pytestmark = pytest.mark.unit


@pytest.fixture
def data() -> dict:
    return {
        "version": 1,
        "topics": [
            {
                "id": "age",
                "label": "Age",
                "ask": [r"\byour age\b", r"\bhow old are you\b"],
                "state": [r"\bage\s*:\s*\d{2}\b"],
            },
            {
                "id": "family",
                "label": "Family",
                "ask": [r"\bare you married\b", r"\byour age\b"],
            },
        ],
    }


def broken(data: dict, message: str, change) -> None:
    """Apply `change` to a copy of the data and expect a refusal that says `message`."""
    bad = copy.deepcopy(data)
    change(bad)
    with pytest.raises(ProtectedTopicsError, match=message):
        build_protected_topics(bad)


# ── Loading ──────────────────────────────────────────────────────────────────


def test_good_data_builds(data):
    topics = build_protected_topics(data)
    assert topics.ids() == ("age", "family")
    assert topics.get("age").label == "Age"
    assert topics.get(" AGE ").id == "age"
    assert topics.get("nothing") is None
    assert topics.get(None) is None


def test_the_label_is_trimmed(data):
    data["topics"][0]["label"] = "  Age  "
    assert build_protected_topics(data).get("age").label == "Age"


def test_the_state_list_is_optional(data):
    topics = build_protected_topics(data)
    assert topics.get("family").state == ()
    assert len(topics.get("age").state) == 1


def test_the_shipped_file_loads_through_both_doors():
    assert load_protected_topics().ids() == get_protected_topics().ids()
    assert DEFAULT_TOPICS_PATH.name == "protected_topics.yaml"
    assert get_protected_topics() is get_protected_topics()


def test_a_missing_file_is_a_clear_error(tmp_path):
    with pytest.raises(ProtectedTopicsError, match="cannot read"):
        load_protected_topics(tmp_path / "nothing.yaml")


def test_a_file_that_is_not_yaml_is_a_clear_error(tmp_path):
    path = tmp_path / "bad.yaml"
    path.write_text("topics: [unclosed", encoding="utf-8")
    with pytest.raises(ProtectedTopicsError, match="cannot read"):
        load_protected_topics(path)


def test_a_file_can_be_loaded_from_a_path(tmp_path, data):
    import yaml

    path = tmp_path / "own.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    assert load_protected_topics(path).ids() == ("age", "family")


@pytest.mark.parametrize("value", [None, [], "text", 3])
def test_the_file_must_be_a_mapping(value):
    with pytest.raises(ProtectedTopicsError, match="mapping"):
        build_protected_topics(value)


def test_unknown_top_level_key_is_refused(data):
    broken(data, "unknown top-level key: extra", lambda d: d.update(extra=1))


@pytest.mark.parametrize("version", [None, 0, 2, "1"])
def test_only_version_one_is_accepted(data, version):
    broken(data, "version must be 1", lambda d: d.update(version=version))


@pytest.mark.parametrize("topics", [None, [], "age", {}])
def test_topics_must_be_a_non_empty_list(data, topics):
    broken(data, "topics must be a non-empty list", lambda d: d.update(topics=topics))


def test_a_topic_must_be_a_mapping(data):
    broken(
        data, r"topics\[0\] must be a mapping", lambda d: d["topics"].insert(0, "age")
    )


@pytest.mark.parametrize("topic_id", [None, "", "Age", "a b", "-age", "x" * 70, 4])
def test_the_id_must_be_a_lower_case_slug(data, topic_id):
    broken(
        data,
        "id must be a lower-case slug",
        lambda d: d["topics"][0].update(id=topic_id),
    )


def test_the_id_must_be_unique(data):
    broken(data, "the id is used twice", lambda d: d["topics"][1].update(id="age"))


def test_unknown_topic_key_is_refused(data):
    broken(
        data, "topic age: unknown key note", lambda d: d["topics"][0].update(note="x")
    )


@pytest.mark.parametrize("label", [None, "", "  ", 3])
def test_the_label_must_be_text(data, label):
    broken(
        data,
        "label must be a non-empty string",
        lambda d: d["topics"][0].update(label=label),
    )


@pytest.mark.parametrize("ask", [None, []])
def test_ask_must_not_be_empty(data, ask):
    broken(
        data,
        "topic age ask must not be empty",
        lambda d: d["topics"][0].update(ask=ask),
    )


def test_ask_and_state_must_be_lists(data):
    broken(data, "ask must be a list", lambda d: d["topics"][0].update(ask="your age"))
    broken(data, "state must be a list", lambda d: d["topics"][0].update(state="age"))


@pytest.mark.parametrize("pattern", [None, "", "   ", 5, ["x"]])
def test_a_pattern_must_be_a_non_empty_string(data, pattern):
    broken(
        data,
        "a pattern must be a non-empty string",
        lambda d: d["topics"][0]["ask"].append(pattern),
    )


def test_a_pattern_that_does_not_compile_is_refused(data):
    broken(
        data, r"ask\[2\]: bad pattern", lambda d: d["topics"][0]["ask"].append("(open")
    )


@pytest.mark.parametrize("pattern", [r"x*", r"(?:)", r"(?=)", r"a?"])
def test_a_pattern_that_matches_empty_text_is_refused(data, pattern):
    broken(
        data,
        "matches empty text",
        lambda d: d["topics"][0]["state"].append(pattern),
    )


def test_a_pattern_listed_twice_in_a_topic_is_refused(data):
    broken(
        data,
        "the pattern is listed twice",
        lambda d: d["topics"][0]["ask"].append(r"\byour age\b"),
    )


def test_the_same_pattern_in_two_topics_is_allowed(data):
    topics = build_protected_topics(data)
    assert topics.question_topics("What is your age?") == ("age", "family")


def test_error_messages_name_the_place(data):
    bad = copy.deepcopy(data)
    bad["topics"][1]["ask"].append("(open")
    with pytest.raises(ProtectedTopicsError) as info:
        build_protected_topics(bad)
    assert "topic family ask[2]" in str(info.value)


# ── Normalising a question ───────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Are you MARRIED?", "are you married"),
        ("  How   old are you?!  ", "how old are you"),
        ("What's your age?", "what is your age"),
        ("What\u2019s your age?", "what is your age"),
        ("You're married, aren't you?", "you are married are you"),
        ("Aren't you married?", "are you married"),
        ("Don't you have kids?", "do you have kids"),
        ("Won't you be moving?", "will you be moving"),
        (
            "I've been, I'll go, I'd say, I'm sure",
            "i have been i will go i would say i am sure",
        ),
        ("one-to-one, e-mail", "one to one e mail"),
        ("", ""),
        (None, ""),
        ("???", ""),
    ],
)
def test_normalise_question(text, expected):
    assert normalise_question(text) == expected


def test_the_negative_form_is_the_same_question(data):
    topics = build_protected_topics(data)
    assert topics.is_discriminatory_question("Aren't you married?")
    assert topics.is_discriminatory_question("Are you married?")


# ── Questions ────────────────────────────────────────────────────────────────


def test_a_question_that_asks_is_flagged(data):
    topics = build_protected_topics(data)
    assert topics.question_topics("Tell me, how old are you?") == ("age",)
    assert topics.is_discriminatory_question("ARE YOU MARRIED")


def test_a_clean_question_is_not_flagged(data):
    topics = build_protected_topics(data)
    assert topics.question_topics("Describe a project you led.") == ()
    assert not topics.is_discriminatory_question("Describe a project you led.")


@pytest.mark.parametrize("text", [None, "", "   ", "?!"])
def test_no_text_is_not_flagged(data, text):
    topics = build_protected_topics(data)
    assert topics.question_topics(text) == ()
    assert topics.statements(text) == ()


def test_topics_come_back_in_file_order_without_repeats(data):
    topics = build_protected_topics(data)
    assert topics.question_topics("Are you married? And how old are you?") == (
        "age",
        "family",
    )


def test_ask_patterns_run_on_the_normalised_question(data):
    topics = build_protected_topics(data)
    # Punctuation and case are gone before matching, so a pattern with a comma or a
    # capital would never fire; the plain words do.
    assert topics.is_discriminatory_question("Are...you...MARRIED?!")


# ── Statements ───────────────────────────────────────────────────────────────


def test_a_statement_gives_the_topic_and_the_span(data):
    topics = build_protected_topics(data)
    text = "Name: A\nAge: 28\nSkills: Python"
    (found,) = topics.statements(text)
    assert found.topic == "age"
    assert text[found.start : found.end] == "Age: 28"


def test_statements_are_matched_ignoring_case(data):
    topics = build_protected_topics(data)
    (found,) = topics.statements("AGE : 41")
    assert (found.start, found.end) == (0, 8)


def test_statements_of_different_topics_are_sorted_by_position():
    topics = build_protected_topics(
        {
            "version": 1,
            "topics": [
                {"id": "later", "label": "L", "ask": ["x1"], "state": [r"zzz\d"]},
                {"id": "earlier", "label": "E", "ask": ["x2"], "state": [r"aaa\d"]},
            ],
        }
    )
    found = topics.statements("aaa1 then zzz2 then aaa3")
    assert [(s.topic, s.start) for s in found] == [
        ("earlier", 0),
        ("later", 10),
        ("earlier", 20),
    ]


def test_every_match_is_reported_in_order(data):
    topics = build_protected_topics(data)
    found = topics.statements("age: 28 and later age: 29")
    assert [(s.start, s.end) for s in found] == [(0, 7), (18, 25)]


def test_a_statement_keeps_no_words(data):
    topics = build_protected_topics(data)
    (found,) = topics.statements("age: 28")
    assert set(vars(found)) == {"topic", "start", "end"}
    assert "28" not in repr(found)


def test_a_statement_pattern_is_not_used_for_questions(data):
    topics = build_protected_topics(data)
    assert topics.question_topics("age: 28") == ()


def test_an_ask_pattern_is_not_used_for_statements(data):
    topics = build_protected_topics(data)
    assert topics.statements("how old are you") == ()
