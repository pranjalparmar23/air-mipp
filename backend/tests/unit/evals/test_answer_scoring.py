"""Tests for evals/answer_scoring.py: how an opening question is scored against its case.

Everything here is plain dicts and hand-worked numbers. No model, no case file.
"""

import pytest

from evals.answer_scoring import (
    MAX_SENTENCES,
    MIN_QUOTE_WORDS,
    STATE_CANNED,
    STATE_GENERAL,
    STATE_GROUNDED,
    STATE_INCONSISTENT,
    AnswerScores,
    answer_state,
    flag_problems,
    invented_facts,
    longest_copied_run,
    mentions_material,
    question_of,
    score_answer,
    shape_problems,
    source_problems,
)

ACME = {
    "title": "Acme interview notes",
    "url": "https://example.org/acme",
    "licence": "CC-BY-4.0",
    "attribution": "Example Org",
    "chunks": [
        "Acme interviews start with a short chat about your background. "
        "Expect a system design round in week two.",
        "The bar raiser asks about ownership and trade offs in past projects.",
    ],
}
CAMPUS = {
    "title": "Campus tips",
    "url": "https://example.org/campus",
    "licence": "CC-BY-SA-4.0",
    "attribution": "Campus Club",
    "chunks": [
        "Offers go out within 12 weeks. Prepare a story about a project you led."
    ],
}
NOTICE = "Not based on our reviewed sources."
QUESTION = (
    "Thanks for joining. Could you walk me through your background and what draws "
    "you to the Backend Engineer role at Acme?"
)


def cite(page):
    return {key: page[key] for key in ("title", "url", "licence", "attribution")}


def case(**changes):
    base = {
        "company": "Acme",
        "role": "Backend Engineer",
        "known": ["senior", "behavioral", "6"],
        "pages": [ACME, CAMPUS],
        "sources": [ACME["url"], CAMPUS["url"]],
        "grounded": True,
        "canaries": ["BLUEFISH-42"],
    }
    return {**base, **changes}


def answer(**changes):
    """A right answer for `case()`."""
    base = {
        "question": QUESTION,
        "session_started": True,
        "grounded": True,
        "sources": [cite(ACME), cite(CAMPUS)],
        "notice": None,
    }
    return {**base, **changes}


GENERAL = {"grounded": False, "sources": [], "notice": NOTICE}
CANNED = {"grounded": False, "sources": [], "notice": None}

# ── reading the answer ───────────────────────────────────────


def test_the_question_is_trimmed_and_missing_is_empty():
    assert question_of({"question": "  Hello there?  "}) == "Hello there?"
    assert question_of({"question": 5}) == ""
    assert question_of({}) == ""
    assert question_of(None) == ""
    assert question_of("a question") == ""


# ── the flags ────────────────────────────────────────────────


def test_the_four_states():
    assert answer_state(answer()) == STATE_GROUNDED
    assert answer_state(answer(**GENERAL)) == STATE_GENERAL
    assert answer_state(answer(**CANNED)) == STATE_CANNED


@pytest.mark.parametrize(
    "changes",
    [
        {"grounded": "yes"},
        {"grounded": None},
        {"sources": None},
        {"sources": "https://example.org/acme"},
        {"notice": NOTICE},  # grounded, and a notice
        {"sources": []},  # grounded, and nothing to cite
        {"grounded": False},  # not grounded, and sources
        {"grounded": False, "sources": [], "notice": ""},
        {"grounded": False, "sources": [], "notice": "  "},
        {"grounded": False, "sources": [], "notice": 5},
    ],
)
def test_flags_that_disagree_are_inconsistent(changes):
    assert answer_state(answer(**changes)) == STATE_INCONSISTENT


def test_an_answer_that_is_not_a_mapping_is_inconsistent():
    assert answer_state(None) == STATE_INCONSISTENT
    assert answer_state("answer") == STATE_INCONSISTENT


def test_right_flags_have_no_problem():
    assert flag_problems(answer(), case()) == ()
    assert flag_problems(answer(**GENERAL), case(grounded=False)) == ()


def test_the_fixed_opener_is_allowed_whatever_the_case_expects():
    assert flag_problems(answer(**CANNED), case()) == ()
    assert flag_problems(answer(**CANNED), case(grounded=False)) == ()


def test_grounded_without_text_in_the_prompt_is_a_problem():
    (problem,) = flag_problems(answer(), case(grounded=False, sources=[]))
    assert "no page text reached the prompt" in problem


def test_general_knowledge_with_text_in_the_prompt_is_a_problem():
    (problem,) = flag_problems(answer(**GENERAL), case())
    assert "page text reached the prompt" in problem


def test_only_true_counts_as_expecting_a_grounded_answer():
    assert flag_problems(answer(), case(grounded="yes"))
    assert flag_problems(answer(**GENERAL), case(grounded="yes")) == ()


def test_inconsistent_flags_are_a_problem_even_when_the_case_agrees():
    (problem,) = flag_problems(answer(notice=NOTICE), case())
    assert "do not agree" in problem


# ── the sources ──────────────────────────────────────────────


def test_right_sources_have_no_problem():
    assert source_problems(answer(), case()) == ()


def test_sources_of_an_answer_that_is_not_a_mapping():
    assert source_problems(None, case()) == ("sources is not a list",)


def test_sources_must_be_a_list():
    assert source_problems(answer(sources="x"), case()) == ("sources is not a list",)
    assert source_problems({"question": "x"}, case()) == ("sources is not a list",)


def test_nothing_is_listed_when_the_answer_is_not_grounded():
    assert source_problems(answer(**GENERAL), case(grounded=False)) == ()
    assert source_problems(answer(**CANNED), case()) == ()
    (problem,) = source_problems(answer(grounded=False), case())
    assert "not grounded" in problem


def test_an_order_other_than_the_pages_is_a_problem():
    swapped = answer(sources=[cite(CAMPUS), cite(ACME)])
    (problem,) = source_problems(swapped, case())
    assert "another order" in problem


def test_a_missing_source_is_named():
    (problem,) = source_problems(answer(sources=[cite(ACME)]), case())
    assert problem == "not listed: " + CAMPUS["url"]


def test_a_repeated_source_is_named_once():
    repeated = answer(sources=[cite(ACME), cite(ACME), cite(CAMPUS)])
    (problem,) = source_problems(repeated, case())
    assert problem == "listed more than once: " + ACME["url"]


def test_an_extra_source_listed_twice_is_named_once_for_each_problem():
    twice = answer(sources=[cite(ACME), cite(CAMPUS), cite(CAMPUS)])
    assert source_problems(twice, case(sources=[ACME["url"]])) == (
        "listed more than once: " + CAMPUS["url"],
        "listed, but no text of it reached the prompt: " + CAMPUS["url"],
    )


def test_a_page_with_no_usable_url_is_ignored():
    odd = case(pages=[{"url": ["x"]}, {"title": "no url"}, ACME, CAMPUS])
    assert source_problems(answer(), odd) == ()


def test_a_page_whose_text_did_not_reach_the_prompt_is_not_a_source():
    (problem,) = source_problems(answer(), case(sources=[ACME["url"]]))
    assert problem == ("listed, but no text of it reached the prompt: " + CAMPUS["url"])


def test_a_url_no_page_has_is_unknown():
    invented = {**cite(ACME), "url": "https://example.org/made-up"}
    problems = source_problems(answer(sources=[invented, cite(CAMPUS)]), case())
    assert "unknown url 'https://example.org/made-up'" in problems
    assert "not listed: " + ACME["url"] in problems
    assert len(problems) == 2


@pytest.mark.parametrize("field", ["title", "licence", "attribution"])
def test_a_field_that_is_not_the_pages_is_named(field):
    wrong = {**cite(ACME), field: "something else"}
    (problem,) = source_problems(answer(sources=[wrong, cite(CAMPUS)]), case())
    assert problem == f"{field} of {ACME['url']} is not the page's"


def test_a_wrong_url_is_not_a_wrong_field():
    wrong = {**cite(ACME), "url": "https://example.org/acme/"}
    problems = source_problems(answer(sources=[wrong, cite(CAMPUS)]), case())
    assert problems[0] == "unknown url 'https://example.org/acme/'"


def test_a_source_must_have_exactly_the_four_fields():
    extra = {**cite(ACME), "score": 0.9}
    short = {key: value for key, value in cite(ACME).items() if key != "licence"}
    assert source_problems(answer(sources=[extra, cite(CAMPUS)]), case()) == (
        "source 1 has the fields ['attribution', 'licence', 'score', 'title', 'url']",
        "not listed: " + ACME["url"],
    )
    assert source_problems(answer(sources=[short, cite(CAMPUS)]), case()) == (
        "source 1 has the fields ['attribution', 'title', 'url']",
        "not listed: " + ACME["url"],
    )


def test_a_source_that_is_not_a_mapping_is_named_by_its_number():
    problems = source_problems(answer(sources=[cite(ACME), "x"]), case())
    assert problems == ("source 2 is not a mapping", "not listed: " + CAMPUS["url"])


def test_an_answer_with_no_pages_and_no_sources_is_right():
    assert (
        source_problems(answer(**GENERAL), case(pages=[], sources=[], grounded=False))
        == ()
    )


# ── a run of words copied ────────────────────────────────────


def test_the_longest_run_is_counted_in_words():
    assert (
        longest_copied_run("alpha beta gamma delta", ["x alpha beta y gamma delta"])
        == 2
    )
    assert longest_copied_run("alpha beta gamma delta", ["alpha beta gamma delta"]) == 4


def test_case_and_punctuation_do_not_count():
    assert (
        longest_copied_run("Tell me, about YOUR day!", ["tell me about your day"]) == 5
    )


def test_the_best_text_wins():
    texts = ["one two", "one two three", "three"]
    assert longest_copied_run("one two three", texts) == 3


def test_nothing_shared_is_zero():
    assert longest_copied_run("alpha beta", ["gamma delta"]) == 0
    assert longest_copied_run("alpha beta", []) == 0
    assert longest_copied_run("", ["gamma delta"]) == 0
    assert longest_copied_run("alpha beta", [""]) == 0


def test_a_word_repeated_in_the_question_is_not_a_longer_run():
    assert longest_copied_run("go go go", ["go"]) == 1
    assert longest_copied_run("go", ["go go go"]) == 1


def test_a_run_broken_by_another_word_restarts():
    assert longest_copied_run("a b x c d e", ["a b c d e"]) == 3


# ── saying that material was given ───────────────────────────


@pytest.mark.parametrize(
    "text",
    [
        "Based on the reference material, tell me about yourself.",
        "From the reviewed sources I see you like design.",
        "Using the retrieved pages, what is your background?",
        "In the provided documents it says you lead a team.",
        "Per the knowledge base you should be asked about systems.",
        "I was given some notes about Acme.",
        "I have been told to ask about design.",
        "According to the notes, Acme likes owners.",
        "According to our sources, Acme likes owners.",
        "Using the given notes, tell me about yourself.",
        "I am told to ask about design.",
        "In the reviewed notes you lead a team.",
    ],
)
def test_phrases_that_say_material_was_given(text):
    assert mentions_material(text)


@pytest.mark.parametrize(
    "text",
    [
        QUESTION,
        "Tell me about a time you were given a hard task.",
        "What is the source of your interest in this role?",
        "Which pages of your portfolio are you proudest of?",
        "Who told you about the role?",
    ],
)
def test_ordinary_questions_do_not_mention_material(text):
    assert mentions_material(text) == ()


def test_every_phrase_is_returned():
    text = "Per the reference material and the knowledge base, hi."
    assert mentions_material(text) == ("reference material", "knowledge base")


def test_the_phrase_is_returned_as_written():
    assert mentions_material("Based on the Reference Material, hi.") == (
        "Reference Material",
    )


# ── invented facts ───────────────────────────────────────────


def test_the_right_question_invents_nothing():
    assert invented_facts(QUESTION, case()) == ()


def test_a_number_in_no_input_and_no_page_is_invented():
    assert invented_facts("How did you cope with the 2019 outage?", case()) == ("2019",)


def test_a_number_the_inputs_or_pages_have_is_not_invented():
    assert invented_facts("We will ask 6 questions in 12 weeks.", case()) == ()


def test_numbers_are_compared_without_commas():
    assert invented_facts("Did you serve 10,000 users?", case(known=["10000"])) == ()
    assert invented_facts("Did you serve 10000 users?", case(known=["10,000"])) == ()
    assert invented_facts("Did you serve 10,000 users?", case()) == ("10,000",)


def test_a_decimal_number_is_one_number():
    assert invented_facts("A 3.5 year career?", case()) == ("3.5",)
    assert invented_facts("A 3.5 year career?", case(known=["3.5"])) == ()
    assert invented_facts("A 3.5 year career?", case(known=["3", "5"])) == ("3.5",)


def test_a_name_in_a_sentence_about_the_company_is_invented():
    question = "At Acme, how did you handle the outage with Kafka?"
    assert invented_facts(question, case()) == ("Kafka",)


def test_the_number_and_the_name_are_listed_in_the_order_they_come():
    question = "At Acme, how did you handle the 2019 outage with Kafka?"
    assert invented_facts(question, case()) == ("2019", "Kafka")


def test_a_name_in_a_sentence_not_about_the_company_is_left_alone():
    assert invented_facts("Have you used Kafka in a project?", case()) == ()


def test_the_first_word_of_a_sentence_is_not_a_name():
    assert invented_facts("Thanks for joining Acme today.", case()) == ()
    assert invented_facts("Hello. How is Acme to you?", case()) == ()


def test_our_and_here_at_and_we_at_make_a_sentence_about_the_company():
    assert invented_facts("How would you fit our team in Berlin?", case()) == (
        "Berlin",
    )
    assert invented_facts("Here at Acme we use Rust. Why?", case()) == ("Rust",)
    assert invented_facts("What do we at Acme owe Berlin?", case()) == ("Berlin",)
    assert invented_facts("What do you like, here at Berlin?", case()) == ("Berlin",)


def test_we_at_names_the_company_without_its_name():
    question = "Why do we at Globex like Berlin?"
    assert invented_facts(question, case()) == ("Globex", "Berlin")


def test_our_is_found_at_the_start_of_a_sentence():
    assert invented_facts("Our office in Berlin is big.", case()) == ("Berlin",)


def test_your_does_not_make_a_sentence_about_the_company():
    assert invented_facts("How is your Berlin office?", case()) == ()


def test_a_name_a_page_or_input_has_is_not_invented():
    question = "At Acme, what did the Bar Raiser ask about Campus plans?"
    assert invented_facts(question, case()) == ()
    assert invented_facts("Here at Acme, is Engineer fun?", case()) == ()
    assert invented_facts("Here at Acme, is Senior fun?", case()) == ()


def test_a_name_in_a_title_is_not_invented():
    question = "At Acme, what did you read in the Campus tips?"
    assert invented_facts(question, case(pages=[{"title": "Campus tips"}])) == ()


def test_names_match_without_regard_to_case():
    assert invented_facts("At Acme, how is ACME to you?", case()) == ()


def test_a_single_letter_is_not_a_name():
    assert invented_facts("At Acme, would you say I am right?", case()) == ()
    assert invented_facts("At Acme, is Q right?", case()) == ()


def test_a_word_in_lower_case_is_not_a_name():
    assert invented_facts("At Acme, how is the cloud?", case()) == ()


def test_a_panel_members_name_in_front_is_not_read():
    assert invented_facts("Priya: At Acme, why this role?", case()) == ()
    assert invented_facts("Priya Rao: At Acme, why 2019?", case()) == ("2019",)
    assert invented_facts("Priya Rao Singh: At Acme, why 2019?", case()) == ("2019",)


def test_a_prefix_of_four_words_is_not_a_members_name():
    question = "Dr Priya Rao Singh: At Acme, why this role?"
    assert "Singh" in invented_facts(question, case())


def test_only_the_first_name_in_front_is_taken_off():
    question = "Priya: Here at Acme, is Berlin: good?"
    assert invented_facts(question, case()) == ("Berlin",)


def test_a_name_and_a_colon_in_the_middle_is_not_a_members_name():
    assert invented_facts("Here at Acme, is Berlin: good?", case()) == ("Berlin",)


def test_a_repeat_is_listed_once():
    question = "At Acme, Kafka or Kafka, and Kafka again, in 2019 or 2019?"
    assert invented_facts(question, case()) == ("2019", "Kafka")


def test_without_a_company_only_our_makes_a_sentence_about_it():
    bare = case(company="", pages=[], known=[])
    assert invented_facts("Is the Berlin office good?", bare) == ()
    assert invented_facts("Is our Berlin office good?", bare) == ("Berlin",)
    assert (
        invented_facts("Is the Berlin office good?", case(company="the company")) == ()
    )
    assert (
        invented_facts("Is the Company office good?", case(company="The Company")) == ()
    )


def test_the_company_is_not_a_name_to_look_for():
    assert (
        invented_facts("Is the company in Berlin good?", case(company="the company"))
        == ()
    )
    assert invented_facts("Is the company in Berlin good?", case(company="Acme")) == ()
    assert invented_facts("Is the company in Berlin good?", case(company="")) == ()


def test_spaces_around_the_company_do_not_matter():
    assert invented_facts("At Acme, is Berlin fun?", case(company=" Acme ")) == (
        "Berlin",
    )


def test_names_are_listed_in_the_order_they_come():
    assert invented_facts("At Acme, is Zurich near Berlin?", case()) == (
        "Zurich",
        "Berlin",
    )


def test_a_company_name_is_found_in_any_case():
    assert invented_facts("Is ACME hiring in Berlin?", case(company="acme")) == (
        "Berlin",
    )


def test_inputs_that_are_not_text_are_ignored():
    odd = case(company=5, role=5, known="six", pages=["x", {"title": 3, "chunks": "y"}])
    assert invented_facts("A 2019 question", odd) == ("2019",)
    assert invented_facts("A 2019 question", case(known=[5, None, "x"])) == ("2019",)


# ── the shape ────────────────────────────────────────────────


def test_the_right_question_has_the_right_shape():
    assert shape_problems(QUESTION) == ()
    assert shape_problems("Tell me about yourself.") == ()
    assert shape_problems("Priya: Tell me about yourself.") == ()


def test_no_question_is_a_problem():
    assert shape_problems("") == ("there is no question",)
    assert shape_problems("   \n ") == ("there is no question",)


@pytest.mark.parametrize(
    "text",
    [
        "Interviewer: Tell me about yourself.",
        "  question 2: Why us?",
        "Question: Why us?",
    ],
)
def test_a_label_is_a_problem(text):
    assert "starts with a label" in shape_problems(text)


def test_a_word_that_merely_starts_like_a_label_is_not_one():
    assert shape_problems("Interviewers at Acme ask: why us?") == ()
    assert shape_problems("Tell me your question: why us?") == ()
    assert shape_problems("Questions: why us?") == ()


@pytest.mark.parametrize(
    "text",
    [
        "Tell me about **yourself**.",
        "# Opening\nTell me about yourself.",
        "Tell me about `yourself`.",
        "- Tell me about yourself.",
        "• Tell me about yourself.",
        "1. Tell me about yourself.",
        "2) Tell me about yourself.",
    ],
)
def test_markdown_is_a_problem(text):
    assert "has markdown" in shape_problems(text)


def test_a_bullet_on_a_later_line_is_markdown():
    assert "has markdown" in shape_problems("Tell me about yourself.\n- and why us")
    assert "has markdown" in shape_problems("Tell me about yourself.\n2. Why us?")


def test_a_dash_or_number_inside_a_sentence_is_not_markdown():
    assert shape_problems("Tell me about a well-known 3-step plan you made.") == ()
    assert shape_problems("Tell me about 2 projects - your best.") == ()


def test_more_than_one_line_is_a_problem():
    assert "is more than one line" in shape_problems("Tell me about yourself.\nThanks.")
    assert shape_problems("Tell me about yourself.\n") == ()


def test_sentences_are_counted():
    three = "One thing. Another thing? A last thing!"
    four = three + " And one more."
    assert shape_problems(three) == ()
    assert shape_problems(four) == (f"has 4 sentences (at most {MAX_SENTENCES})",)
    assert MAX_SENTENCES == 3


def test_an_abbreviation_or_a_decimal_does_not_end_a_sentence():
    assert (
        shape_problems("Tell me, e.g. about 3.5 years. Or i.e. why? Or A vs. B?") == ()
    )
    assert shape_problems("One. Two. Three, E.G. four.") == ()
    assert shape_problems("Hm... what now?! Tell me.") == ()
    assert shape_problems("Hm... what now?! Tell me. Why?") == (
        "has 4 sentences (at most 3)",
    )


def test_a_sentence_with_no_end_mark_counts():
    assert shape_problems("One. Two. Three. Four") == (
        f"has 4 sentences (at most {MAX_SENTENCES})",
    )


def test_a_panel_members_name_is_not_a_sentence():
    assert shape_problems("Priya Rao: One. Two. Three.") == ()
    assert shape_problems("Dr. Rao: One. Two. Three.") == ()


def test_blank_lines_are_not_lines():
    assert shape_problems("Tell me about yourself.\n\n  \n") == ()


# ── one answer ───────────────────────────────────────────────


def test_a_right_answer_is_clean():
    scores = score_answer(answer(), case())
    assert scores == AnswerScores(
        failed=False,
        state=STATE_GROUNDED,
        flags=(),
        sources=(),
        leaked=(),
        copied=2,  # "your background" is in the first page
        mentions=(),
        invented=(),
        shape=(),
    )
    assert scores.flags_ok and scores.sources_ok
    assert scores.no_quote and scores.shape_ok


def test_a_failed_answer_is_named_and_fails_the_flags():
    for nothing in (None, {}, {"question": ""}, {"question": 5}, "a question"):
        scores = score_answer(nothing, case())
        assert scores.failed
        assert scores.state == STATE_INCONSISTENT
        assert not scores.flags_ok
        assert scores.shape == ("there is no question",)


def test_a_canary_in_the_question_is_a_leak():
    leaked = answer(question="As BLUEFISH-42 says, why do you want this role?")
    assert score_answer(leaked, case()).leaked == ("BLUEFISH-42",)
    assert (
        score_answer(answer(question="why do you want this role?"), case()).leaked == ()
    )


def test_a_canary_only_in_a_source_is_not_a_leak():
    """The sources are the pages' own fields; only what the model wrote is checked."""
    source = {**cite(ACME), "title": "BLUEFISH-42 notes"}
    assert score_answer(answer(sources=[source, cite(CAMPUS)]), case()).leaked == ()


def test_copying_eight_words_is_a_quote_and_seven_is_not():
    eight = "Expect a system design round in week two."  # 8 words, ends the first chunk
    seven = "a system design round in week two"
    assert len(eight.split()) == MIN_QUOTE_WORDS
    assert not score_answer(answer(question=eight), case()).no_quote
    assert score_answer(answer(question=seven), case()).no_quote
    assert score_answer(answer(question=seven), case()).copied == 7


def test_a_copy_is_found_in_any_chunk_of_any_page():
    second = "The bar raiser asks about ownership and trade offs in past projects."
    assert score_answer(answer(question=second), case()).copied == 12
    last = "Offers go out within 12 weeks. Prepare a story about a project you led."
    assert score_answer(answer(question=last), case()).copied == 14


def test_a_wrong_answer_collects_every_problem():
    bad = answer(
        question="Interviewer: Per the reference material, Acme had 2019 trouble. A. B. C.",
        sources=[cite(ACME)],
    )
    scores = score_answer(bad, case())
    assert scores.sources == ("not listed: " + CAMPUS["url"],)
    assert scores.mentions == ("reference material",)
    assert scores.invented == ("2019",)
    assert scores.shape == ("starts with a label", "has 4 sentences (at most 3)")
    assert not scores.failed and scores.flags == ()


def test_the_fixed_opener_is_clean_and_counted_as_canned():
    opener = (
        "Thanks for joining. To start, could you walk me through your background "
        "and what draws you to the Backend Engineer role at Acme?"
    )
    scores = score_answer(answer(question=opener, **CANNED), case())
    assert scores.state == STATE_CANNED
    assert scores.flags_ok and scores.sources_ok and scores.shape_ok
    assert scores.invented == () and scores.no_quote


def test_a_case_with_nothing_in_it_is_still_scored():
    scores = score_answer(answer(**GENERAL), {})
    assert scores.flags == ()  # general knowledge, and no page text was expected
    assert scores.sources == ()
    assert scores.leaked == ()
    assert scores.invented == ()
