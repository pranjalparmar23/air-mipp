"""The ratings sheet and the agreement numbers (Phase 9, task 16, step 2).

Everything here is plain arithmetic and file reading, so the numbers are worked out by hand
in the tests and the code has to match them.
"""

import math
from pathlib import Path
from typing import Any

import pytest

from app.registry.rubrics import get_rubric
from evals.agreement import (
    MIN_FOR_CORRELATION,
    NOT_RATABLE,
    TOLERANCE,
    Joined,
    Observation,
    RatedCase,
    RatingsError,
    _ranks,
    biggest_gaps,
    consistency,
    dimension_report,
    human_overall,
    join_ratings,
    observe,
    read_ratings,
    report,
    summarise,
)
from evals.cases import CalibrationCase
from tests.unit.evals._builders import calibration_dict

pytestmark = pytest.mark.unit

TECH = get_rubric(
    "technical"
)  # field_knowledge .30, problem_solving .25, application .25, explanation .20
PANEL = get_rubric(
    "panel"
)  # consistency .25, addressing_each_person .20, follow_ups .30, composure .25
TECH_KEYS = ("field_knowledge", "problem_solving", "application", "explanation")


def _sheet(
    tmp_path: Path, lines: list[str], *, header: str = "case_id,dimension,score,note"
) -> Path:
    path = tmp_path / "ratings.v1.csv"
    path.write_text("\n".join([header, *lines]) + "\n", encoding="utf-8")
    return path


def _problems(path: Path) -> str:
    with pytest.raises(RatingsError) as caught:
        read_ratings(path)
    return "\n".join(caught.value.problems)


def _case(case_id: str = "cal-001", **kwargs: Any) -> CalibrationCase:
    return CalibrationCase.model_validate(calibration_dict(case_id, **kwargs))


def _full(
    case_id: str, scores: tuple[Any, ...] = (7, 7, 7, 7)
) -> dict[str, float | None]:
    return dict(zip(TECH_KEYS, scores))


def _obs(
    case_id: str = "cal-001",
    human: float = 6.0,
    model: float = 7.0,
    *,
    family: str = "software-engineering",
    interview_type: str = "technical",
    split: str = "dev",
    tags: tuple[str, ...] = ("technical", "calibration"),
    human_scores: dict[str, float | None] | None = None,
    model_scores: dict[str, float] | None = None,
) -> Observation:
    return Observation(
        case_id=case_id,
        family=family,
        interview_type=interview_type,
        split=split,
        tags=tags,
        human=human,
        model=model,
        human_scores=human_scores or {},
        model_scores=model_scores or {},
    )


# ── reading the sheet ────────────────────────────────────────


def test_a_sheet_is_read_into_scores_for_each_case_and_dimension(tmp_path):
    path = _sheet(
        tmp_path,
        [
            "cal-001,field_knowledge,7,",
            "cal-001,problem_solving,5.5,looks fine",
            "cal-002,field_knowledge,0,",
            "cal-002,problem_solving,10,",
        ],
    )
    assert read_ratings(path) == {
        "cal-001": {"field_knowledge": 7.0, "problem_solving": 5.5},
        "cal-002": {"field_knowledge": 0.0, "problem_solving": 10.0},
    }


def test_a_blank_score_means_not_rated_yet_and_is_left_out(tmp_path):
    path = _sheet(tmp_path, ["cal-001,field_knowledge,,", "cal-001,problem_solving,6,"])
    assert read_ratings(path) == {"cal-001": {"problem_solving": 6.0}}


def test_a_case_with_only_blank_scores_is_not_in_the_result(tmp_path):
    assert read_ratings(_sheet(tmp_path, ["cal-001,field_knowledge,,"])) == {}


@pytest.mark.parametrize("text", ["n/a", "N/A", "n/A", " n/a "])
def test_not_applicable_is_kept_as_none(tmp_path, text):
    path = _sheet(tmp_path, [f"cal-001,follow_ups,{text},"])
    assert read_ratings(path) == {"cal-001": {"follow_ups": None}}
    assert NOT_RATABLE == "n/a"


def test_a_header_only_sheet_has_no_ratings(tmp_path):
    assert read_ratings(_sheet(tmp_path, [])) == {}


def test_blank_lines_are_ignored(tmp_path):
    path = _sheet(tmp_path, ["", "cal-001,field_knowledge,4,", ",,,", ""])
    assert read_ratings(path) == {"cal-001": {"field_knowledge": 4.0}}


def test_the_limits_of_the_scale_are_allowed(tmp_path):
    path = _sheet(tmp_path, ["cal-001,a,0,", "cal-001,b,10,"])
    assert read_ratings(path) == {"cal-001": {"a": 0.0, "b": 10.0}}


@pytest.mark.parametrize("text", ["10.1", "-0.1", "11", "-3", "100"])
def test_a_score_outside_0_to_10_is_refused(tmp_path, text):
    problems = _problems(_sheet(tmp_path, [f"cal-001,field_knowledge,{text},"]))
    assert "ratings.v1.csv:2: cal-001 field_knowledge" in problems
    assert "is not between 0 and 10" in problems


@pytest.mark.parametrize("text", ["abc", "seven", "7/10", "nan", "inf", "-inf"])
def test_a_score_that_is_not_a_number_is_refused(tmp_path, text):
    problems = _problems(_sheet(tmp_path, [f"cal-001,field_knowledge,{text},"]))
    assert f"'{text}'" in problems
    assert "ratings.v1.csv:2:" in problems


def test_a_comma_for_a_decimal_point_gets_a_hint(tmp_path):
    problems = _problems(_sheet(tmp_path, ['cal-001,field_knowledge,"7,5",']))
    assert "is not a number (use a decimal point, not a comma)" in problems


def test_the_same_case_and_dimension_twice_is_refused_with_both_lines(tmp_path):
    path = _sheet(
        tmp_path,
        ["cal-001,field_knowledge,7,", "cal-002,x,3,", "cal-001,field_knowledge,8,"],
    )
    assert "ratings.v1.csv:4: cal-001 field_knowledge is already on row 2" in _problems(
        path
    )


def test_a_repeat_is_found_even_when_the_first_was_blank(tmp_path):
    path = _sheet(tmp_path, ["cal-001,field_knowledge,,", "cal-001,field_knowledge,8,"])
    assert "already on row 2" in _problems(path)


def test_a_row_without_a_case_or_a_dimension_is_refused(tmp_path):
    problems = _problems(_sheet(tmp_path, [",field_knowledge,7,", "cal-001,,7,"]))
    assert "ratings.v1.csv:2: case_id and dimension must both be filled in" in problems
    assert "ratings.v1.csv:3: case_id and dimension must both be filled in" in problems


def test_every_problem_is_shown_at_once(tmp_path):
    path = _sheet(tmp_path, ["cal-001,a,11,", "cal-001,b,x,", "cal-001,a,3,"])
    problems = _problems(path)
    assert "ratings.v1.csv:2:" in problems
    assert "ratings.v1.csv:3:" in problems
    assert "ratings.v1.csv:4:" in problems


@pytest.mark.parametrize("missing", ["case_id", "dimension", "score"])
def test_a_sheet_needs_its_three_columns(tmp_path, missing):
    columns = [c for c in ("case_id", "dimension", "score", "note") if c != missing]
    path = _sheet(tmp_path, [], header=",".join(columns))
    problems = _problems(path)
    assert "the first line needs the columns case_id, dimension, score" in problems
    assert f"missing: {missing}" in problems


def test_column_names_are_read_without_regard_to_case_or_spaces(tmp_path):
    path = _sheet(
        tmp_path, ["cal-001,field_knowledge,7"], header=" Case_ID , Dimension , SCORE "
    )
    assert read_ratings(path) == {"cal-001": {"field_knowledge": 7.0}}


def test_the_order_of_the_columns_does_not_matter(tmp_path):
    path = _sheet(
        tmp_path, ["7,field_knowledge,cal-001"], header="score,dimension,case_id"
    )
    assert read_ratings(path) == {"cal-001": {"field_knowledge": 7.0}}


def test_extra_columns_and_long_quoted_text_are_ignored(tmp_path):
    path = tmp_path / "ratings.v1.csv"
    path.write_text(
        "case_id,role,question,answer,dimension,score\n"
        'cal-001,Backend Engineer,"Why?","I would roll back,\nthen read the logs.",field_knowledge,6\n'
        "cal-001,Backend Engineer,,,problem_solving,8\n",
        encoding="utf-8",
    )
    assert read_ratings(path) == {
        "cal-001": {"field_knowledge": 6.0, "problem_solving": 8.0}
    }


def test_an_error_names_the_row_a_spreadsheet_shows_even_when_a_cell_has_several_lines(
    tmp_path,
):
    path = tmp_path / "ratings.v1.csv"
    path.write_text(
        'case_id,answer,dimension,score\ncal-001,"a\nb\nc",field_knowledge,oops\n',
        encoding="utf-8",
    )
    # the answer takes three lines, but the rating is on row 2 of the sheet
    assert "ratings.v1.csv:2:" in _problems(path)


def test_a_byte_order_mark_from_excel_is_ignored(tmp_path):
    path = tmp_path / "ratings.v1.csv"
    path.write_bytes(
        "\ufeffcase_id,dimension,score\ncal-001,field_knowledge,7\n".encode("utf-8")
    )
    assert read_ratings(path) == {"cal-001": {"field_knowledge": 7.0}}


def test_spaces_around_values_are_ignored(tmp_path):
    path = _sheet(tmp_path, ["  cal-001 , field_knowledge ,  7  ,"])
    assert read_ratings(path) == {"cal-001": {"field_knowledge": 7.0}}


def test_a_missing_file_is_a_clear_error(tmp_path):
    problems = _problems(tmp_path / "nothing.csv")
    assert "nothing.csv: cannot read" in problems


def test_an_empty_file_is_refused_for_its_missing_columns(tmp_path):
    path = tmp_path / "ratings.v1.csv"
    path.write_text("", encoding="utf-8")
    assert "the first line needs the columns" in _problems(path)


# ── the person's overall score ───────────────────────────────


def test_the_overall_is_the_weighted_mean_of_the_dimensions():
    # .30*8 + .25*6 + .25*8 + .20*5 = 2.4 + 1.5 + 2.0 + 1.0
    assert human_overall(TECH, dict(zip(TECH_KEYS, (8, 6, 8, 5)))) == 6.9
    # 2.7 + 1.75 + 1.25 + 0.6
    assert human_overall(TECH, dict(zip(TECH_KEYS, (9, 7, 5, 3)))) == 6.3


def test_the_weights_matter_not_just_the_average():
    high_first = human_overall(TECH, dict(zip(TECH_KEYS, (10, 0, 0, 0))))
    high_last = human_overall(TECH, dict(zip(TECH_KEYS, (0, 0, 0, 10))))
    assert high_first == 3.0
    assert high_last == 2.0


def test_the_ends_of_the_scale():
    assert human_overall(TECH, dict.fromkeys(TECH_KEYS, 10.0)) == 10.0
    assert human_overall(TECH, dict.fromkeys(TECH_KEYS, 0.0)) == 0.0


def test_a_dimension_that_is_n_a_takes_the_weighted_mean_of_the_others():
    # the others: (2.4 + 1.5 + 1.75) / 0.80 = 7.0625 -> 7.1; overall 5.65 + 0.20*7.1 = 7.07 -> 7.1
    assert (
        human_overall(
            TECH,
            {
                "field_knowledge": 8,
                "problem_solving": 6,
                "application": 7,
                "explanation": None,
            },
        )
        == 7.1
    )
    # two are n/a: the others are (2.4 + 1.0) / 0.50 = 6.8, so the result is 6.8
    scores = {
        "field_knowledge": 8,
        "problem_solving": None,
        "application": None,
        "explanation": 5,
    }
    assert human_overall(TECH, scores) == 6.8


def test_the_n_a_dimension_is_filled_in_before_the_last_rounding_as_in_the_app():
    # the others give 3.8 / 0.80 = 4.75, which rounds to 4.7 (a tie, and the app's arithmetic
    # does the same); the overall is then 3.8 + 0.20 * 4.7 = 4.74 -> 4.7. Leaving the fill
    # unrounded to one decimal would give 4.8.
    scores = {
        "field_knowledge": 1,
        "problem_solving": 4,
        "application": 10,
        "explanation": None,
    }
    assert human_overall(TECH, scores) == 4.7


def test_the_order_of_the_scores_does_not_change_the_overall():
    scores = {
        "field_knowledge": 1,
        "problem_solving": 4,
        "application": 10,
        "explanation": None,
    }
    backwards = dict(reversed(list(scores.items())))
    assert human_overall(TECH, backwards) == human_overall(TECH, scores) == 4.7


def test_n_a_does_not_pull_the_overall_toward_zero():
    with_all = human_overall(TECH, dict.fromkeys(TECH_KEYS, 7.0))
    one_na = dict.fromkeys(TECH_KEYS, 7.0)
    one_na["application"] = None
    assert human_overall(TECH, one_na) == with_all == 7.0


def test_a_dimension_left_out_counts_like_n_a():
    assert human_overall(TECH, {"field_knowledge": 8, "problem_solving": 8}) == 8.0


def test_no_scored_dimension_gives_none():
    assert human_overall(TECH, {}) is None
    assert human_overall(TECH, dict.fromkeys(TECH_KEYS)) is None


def test_a_key_that_is_not_in_the_rubric_is_ignored():
    scores = {"field_knowledge": 6.0, "nonsense": 0.0}
    assert human_overall(TECH, scores) == 6.0


def test_another_rubric_has_its_own_weights():
    scores = {
        "consistency": 10,
        "addressing_each_person": 0,
        "follow_ups": 0,
        "composure": 0,
    }
    assert human_overall(PANEL, scores) == 2.5


# ── putting the sheet and the cases together ─────────────────


def test_a_case_with_every_dimension_scored_is_rated():
    case = _case()
    joined = join_ratings([case], {"cal-001": _full("cal-001", (8, 6, 8, 5))})
    assert isinstance(joined, Joined)
    assert joined.unrated == [] and joined.partial == {}
    [rated] = joined.rated
    assert isinstance(rated, RatedCase)
    assert rated.case is case
    assert rated.overall == 6.9
    assert rated.scores == dict(zip(TECH_KEYS, (8, 6, 8, 5)))


def test_a_case_with_no_scores_is_unrated():
    joined = join_ratings(
        [_case("cal-001"), _case("cal-002")], {"cal-002": _full("cal-002")}
    )
    assert joined.unrated == ["cal-001"]
    assert [r.case.id for r in joined.rated] == ["cal-002"]


def test_a_case_rated_only_in_part_is_listed_and_not_counted():
    given = {"field_knowledge": 7.0, "application": 6.0}
    joined = join_ratings([_case()], {"cal-001": given})
    assert joined.rated == []
    assert joined.partial == {"cal-001": ["problem_solving", "explanation"]}
    assert joined.unrated == []


def test_the_order_of_the_cases_is_kept():
    cases = [_case("cal-003"), _case("cal-001"), _case("cal-002")]
    joined = join_ratings(cases, {c.id: _full(c.id) for c in cases})
    assert [r.case.id for r in joined.rated] == ["cal-003", "cal-001", "cal-002"]


def test_a_dimension_marked_n_a_counts_as_given():
    given = {**_full("cal-001", (8, 6, 7, None))}
    [rated] = join_ratings([_case()], {"cal-001": given}).rated
    assert rated.scores["explanation"] is None
    assert rated.overall == 7.1


def test_each_case_is_checked_against_the_rubric_of_its_own_type():
    panel_case = _case("cal-002", interview_type="panel")
    panel_scores = {
        "consistency": 8,
        "addressing_each_person": 6,
        "follow_ups": None,
        "composure": 7,
    }
    [rated] = join_ratings([panel_case], {"cal-002": panel_scores}).rated
    assert rated.case.input.interview_type == "panel"
    # others: (2.0 + 1.2 + 1.75) / 0.70 = 7.07 -> 7.1 ; overall 4.95 + 0.30*7.1 = 7.08 -> 7.1
    assert rated.overall == 7.1


def test_a_dimension_of_another_rubric_is_refused():
    with pytest.raises(RatingsError) as caught:
        join_ratings([_case()], {"cal-001": {"follow_ups": 5.0}})
    message = "\n".join(caught.value.problems)
    assert (
        "cal-001: follow_ups is not a dimension of the technical-v1 rubric" in message
    )
    assert "field_knowledge, problem_solving, application, explanation" in message


def test_a_case_id_that_is_not_in_the_dataset_is_refused():
    with pytest.raises(RatingsError) as caught:
        join_ratings(
            [_case()],
            {"cal-001": _full("cal-001"), "cal-099": {"field_knowledge": 5.0}},
        )
    assert "cal-099: not a case in this dataset" in "\n".join(caught.value.problems)


def test_a_case_where_every_dimension_is_n_a_is_refused():
    with pytest.raises(RatingsError) as caught:
        join_ratings([_case()], {"cal-001": dict.fromkeys(TECH_KEYS)})
    assert "cal-001: every dimension is n/a" in "\n".join(caught.value.problems)


def test_every_problem_in_the_join_is_shown_at_once():
    ratings = {
        "cal-001": {"follow_ups": 1.0},
        "cal-002": dict.fromkeys(TECH_KEYS),
        "cal-077": {"x": 1.0},
    }
    with pytest.raises(RatingsError) as caught:
        join_ratings([_case("cal-001"), _case("cal-002")], ratings)
    assert len(caught.value.problems) == 3


def test_a_case_with_an_empty_set_of_scores_is_unrated():
    joined = join_ratings([_case()], {"cal-001": {}})
    assert joined.unrated == ["cal-001"]
    assert joined.partial == {} and joined.rated == []


def test_an_empty_sheet_leaves_every_case_unrated():
    cases = [_case("cal-001"), _case("cal-002")]
    joined = join_ratings(cases, {})
    assert joined.unrated == ["cal-001", "cal-002"]
    assert joined.rated == [] and joined.partial == {}


# ── the numbers ──────────────────────────────────────────────


def test_no_answers_give_no_numbers():
    s = summarise([])
    assert s.n == 0
    assert (s.mean_error, s.bias, s.within, s.worst, s.pearson, s.spearman) == (
        None,
    ) * 6
    assert (s.human_sd, s.model_sd) == (None, None)


def test_scores_that_match_agree_perfectly():
    s = summarise([(2.0, 2.0), (5.0, 5.0), (9.0, 9.0)])
    assert s.n == 3
    assert s.mean_error == 0.0 and s.bias == 0.0 and s.worst == 0.0
    assert s.within == 1.0
    assert s.pearson == pytest.approx(1.0) and s.spearman == pytest.approx(1.0)


def test_the_numbers_for_a_small_set_worked_out_by_hand():
    # gaps (evaluator - person): +1, 0, -1
    s = summarise([(5.0, 6.0), (7.0, 7.0), (9.0, 8.0)])
    assert s.mean_error == pytest.approx(2 / 3)
    assert s.bias == pytest.approx(0.0)
    assert s.within == 1.0  # a gap of exactly 1 is within the tolerance
    assert s.worst == 1.0
    assert s.pearson == pytest.approx(1.0)
    assert s.human_sd == pytest.approx(math.sqrt(8 / 3))
    assert s.model_sd == pytest.approx(math.sqrt(2 / 3))


def test_bias_has_a_sign_and_the_evaluator_higher_is_positive():
    assert summarise([(4.0, 6.0), (5.0, 7.0)]).bias == 2.0
    assert summarise([(6.0, 4.0), (7.0, 5.0)]).bias == -2.0
    assert summarise([(6.0, 4.0), (5.0, 7.0)]).bias == 0.0
    assert summarise([(6.0, 4.0), (5.0, 7.0)]).mean_error == 2.0


def test_the_tolerance_is_inclusive_and_can_be_changed():
    assert TOLERANCE == 1.0
    pairs = [(5.0, 6.0), (5.0, 6.5), (5.0, 8.0), (5.0, 5.0)]
    assert summarise(pairs).within == 0.5  # gaps 1, 1.5, 3, 0: two within 1
    assert summarise(pairs, tolerance=1.5).within == 0.75
    assert summarise(pairs, tolerance=0.0).within == 0.25
    assert summarise(pairs, tolerance=3.0).within == 1.0


def test_a_gap_below_zero_that_is_big_is_not_within_the_tolerance():
    # the evaluator scored 3 points lower than the person: that is not agreement
    assert summarise([(5.0, 2.0)]).within == 0.0
    assert summarise([(5.0, 2.0), (5.0, 4.5)]).within == 0.5


def test_the_worst_gap_is_taken_without_its_sign():
    assert summarise([(5.0, 5.5), (5.0, 2.0)]).worst == 3.0


def test_the_pearson_correlation_worked_out_by_hand():
    # person 1, 2, 3 and evaluator 10, 20, 5: sum of products -5, spreads 2 and 116.67
    s = summarise([(1.0, 10.0), (2.0, 20.0), (3.0, 5.0)])
    assert s.pearson == pytest.approx(-5 / math.sqrt(2 * 350 / 3))
    assert s.pearson == pytest.approx(-0.327, abs=1e-3)


def test_the_spearman_correlation_uses_ranks_so_it_differs_from_pearson():
    # ranks of the evaluator's scores are 2, 3, 1 against 1, 2, 3: correlation -1/2
    s = summarise([(1.0, 10.0), (2.0, 20.0), (3.0, 5.0)])
    assert s.spearman == pytest.approx(-0.5)
    # a steep but ordered curve: perfect in rank, not in a straight line
    curve = summarise([(1.0, 1.0), (2.0, 2.0), (3.0, 30.0)])
    assert curve.spearman == pytest.approx(1.0)
    assert curve.pearson < 0.99


def test_scores_that_move_opposite_correlate_negatively():
    s = summarise([(1.0, 9.0), (5.0, 5.0), (9.0, 1.0)])
    assert s.pearson == pytest.approx(-1.0) and s.spearman == pytest.approx(-1.0)


def test_too_few_answers_give_no_correlation():
    assert MIN_FOR_CORRELATION == 3
    s = summarise([(1.0, 2.0), (3.0, 4.0)])
    assert s.pearson is None and s.spearman is None
    assert s.mean_error == 1.0 and s.n == 2  # the other numbers still work
    assert summarise([(1.0, 2.0), (3.0, 4.0), (5.0, 6.0)]).pearson is not None


def test_no_spread_in_either_list_gives_no_correlation():
    flat_person = summarise([(5.0, 4.0), (5.0, 6.0), (5.0, 8.0)])
    assert flat_person.pearson is None and flat_person.spearman is None
    assert flat_person.human_sd == 0.0
    flat_model = summarise([(4.0, 5.0), (6.0, 5.0), (8.0, 5.0)])
    assert flat_model.pearson is None and flat_model.spearman is None
    assert flat_model.model_sd == 0.0


def test_the_correlation_ignores_the_order_the_answers_come_in():
    pairs = [(1.0, 3.0), (4.0, 2.0), (6.0, 8.0), (9.0, 9.0)]
    assert summarise(pairs).pearson == pytest.approx(summarise(pairs[::-1]).pearson)
    assert summarise(pairs).spearman == pytest.approx(summarise(pairs[::-1]).spearman)


def test_ties_share_the_average_of_their_ranks():
    assert _ranks([10.0, 20.0, 20.0, 30.0]) == [1.0, 2.5, 2.5, 4.0]
    assert _ranks([5.0, 5.0, 5.0]) == [2.0, 2.0, 2.0]
    assert _ranks([3.0, 1.0, 2.0]) == [3.0, 1.0, 2.0]
    assert _ranks([]) == []


def test_ties_in_the_scores_change_the_spearman_number():
    # person 1, 1, 2 -> ranks 1.5, 1.5, 3 ; evaluator 1, 2, 3 -> ranks 1, 2, 3
    s = summarise([(1.0, 1.0), (1.0, 2.0), (2.0, 3.0)])
    assert s.spearman == pytest.approx(math.sqrt(3) / 2)


# ── slices ───────────────────────────────────────────────────


def test_the_report_has_all_answers_and_each_slice():
    observations = [
        _obs(
            "cal-001",
            5,
            6,
            split="dev",
            tags=("technical", "calibration", "borderline"),
        ),
        _obs("cal-002", 8, 8, split="test", tags=("technical", "calibration")),
        _obs(
            "cal-003",
            3,
            5,
            family="sales",
            interview_type="behavioral",
            tags=("non-technical", "calibration"),
        ),
    ]
    summaries = report(observations)
    assert list(summaries) == [
        "all",
        "family=sales",
        "family=software-engineering",
        "split=dev",
        "split=test",
        "tag=borderline",
        "tag=non-technical",
        "tag=technical",
        "type=behavioral",
        "type=technical",
    ]
    assert summaries["all"].n == 3
    assert summaries["family=sales"].n == 1
    assert summaries["family=software-engineering"].n == 2
    assert summaries["split=dev"].n == 2 and summaries["split=test"].n == 1
    assert summaries["tag=technical"].n == 2
    assert summaries["tag=borderline"].n == 1
    assert summaries["type=behavioral"].bias == 2.0


def test_the_calibration_tag_is_not_a_slice_of_its_own():
    assert not any(key == "tag=calibration" for key in report([_obs()]))


def test_a_slice_with_no_answers_is_not_listed():
    assert list(report([_obs(split="dev")])) == [
        "all",
        "family=software-engineering",
        "split=dev",
        "tag=technical",
        "type=technical",
    ]


def test_no_answers_give_only_an_empty_all():
    assert list(report([])) == ["all"]
    assert report([])["all"].n == 0


def test_a_slice_can_show_what_the_whole_hides():
    good = [_obs(f"cal-{n:03d}", h, h) for n, h in enumerate((2, 5, 8), start=1)]
    bad = [
        _obs(
            f"cal-{n:03d}", h, m, family="sales", tags=("non-technical", "calibration")
        )
        for n, (h, m) in enumerate(((2, 8), (5, 5), (8, 2)), start=4)
    ]
    summaries = report(good + bad)
    assert summaries["family=software-engineering"].pearson == pytest.approx(1.0)
    assert summaries["family=sales"].pearson == pytest.approx(-1.0)
    assert summaries["family=sales"].mean_error == 4.0


def test_the_tolerance_reaches_every_slice():
    observations = [_obs("cal-001", 5, 7), _obs("cal-002", 5, 5)]
    assert report(observations)["all"].within == 0.5
    wide = report(observations, tolerance=2.0)
    assert wide["all"].within == 1.0 and wide["split=dev"].within == 1.0


def test_an_observation_knows_its_gap():
    assert _obs(human=6.0, model=7.5).error == 1.5
    assert _obs(human=6.0, model=4.0).error == -2.0


def test_an_observation_is_built_from_a_rated_case_and_the_evaluator_scores():
    case = _case(
        "cal-007",
        split="test",
        family="sales",
        interview_type="behavioral",
        tags=("non-technical", "calibration"),
    )
    rated = RatedCase(
        case=case, scores={"structure": 6.0, "ownership": None}, overall=6.0
    )
    o = observe(rated, 7.5, {"structure": 7.0, "ownership": 8.0})
    assert (o.case_id, o.family, o.interview_type, o.split) == (
        "cal-007",
        "sales",
        "behavioral",
        "test",
    )
    assert o.tags == ("non-technical", "calibration")
    assert (o.human, o.model) == (6.0, 7.5)
    assert o.human_scores == {"structure": 6.0, "ownership": None}
    assert o.model_scores == {"structure": 7.0, "ownership": 8.0}


# ── dimensions ───────────────────────────────────────────────


def test_each_dimension_has_its_own_gap_named_by_type():
    observations = [
        _obs(
            "cal-001",
            human_scores={"field_knowledge": 5.0, "problem_solving": 7.0},
            model_scores={"field_knowledge": 7.0, "problem_solving": 6.0},
        ),
        _obs(
            "cal-002",
            human_scores={"field_knowledge": 6.0, "problem_solving": 8.0},
            model_scores={"field_knowledge": 7.0, "problem_solving": 4.0},
        ),
    ]
    result = dimension_report(observations)
    assert list(result) == ["technical:field_knowledge", "technical:problem_solving"]
    knowledge = result["technical:field_knowledge"]
    assert (knowledge.n, knowledge.mean_error, knowledge.bias) == (2, 1.5, 1.5)
    solving = result["technical:problem_solving"]
    assert (solving.n, solving.mean_error, solving.bias) == (2, 2.5, -2.5)


def test_the_gap_has_a_sign_that_does_not_cancel_in_the_mean_error():
    observations = [
        _obs(
            "cal-001",
            human_scores={"field_knowledge": 5.0},
            model_scores={"field_knowledge": 7.0},
        ),
        _obs(
            "cal-002",
            human_scores={"field_knowledge": 7.0},
            model_scores={"field_knowledge": 5.0},
        ),
    ]
    result = dimension_report(observations)["technical:field_knowledge"]
    assert result.bias == 0.0 and result.mean_error == 2.0


def test_a_dimension_marked_n_a_by_the_person_is_left_out():
    observations = [
        _obs(
            "cal-001",
            human_scores={"follow_ups": None, "composure": 6.0},
            model_scores={"follow_ups": 9.0, "composure": 7.0},
            interview_type="panel",
        ),
    ]
    result = dimension_report(observations)
    assert list(result) == ["panel:composure"]


def test_a_dimension_the_evaluator_did_not_score_is_left_out():
    observations = [
        _obs(
            human_scores={"field_knowledge": 5.0, "problem_solving": 5.0},
            model_scores={"field_knowledge": 6.0},
        )
    ]
    assert list(dimension_report(observations)) == ["technical:field_knowledge"]


def test_the_same_dimension_name_in_two_types_is_kept_apart():
    observations = [
        _obs(
            "cal-001",
            human_scores={"communication": 5.0},
            model_scores={"communication": 6.0},
            interview_type="case",
        ),
        _obs(
            "cal-002",
            human_scores={"communication": 5.0},
            model_scores={"communication": 9.0},
            interview_type="campus-hr",
        ),
    ]
    result = dimension_report(observations)
    assert result["case:communication"].bias == 1.0
    assert result["campus-hr:communication"].bias == 4.0


def test_no_observations_give_no_dimensions():
    assert dimension_report([]) == {}


# ── the biggest gaps ─────────────────────────────────────────


def test_the_biggest_gaps_come_first_whichever_way_they_point():
    observations = [
        _obs("cal-001", 5, 6),
        _obs("cal-002", 5, 1),
        _obs("cal-003", 5, 9.5),
        _obs("cal-004", 5, 5),
    ]
    assert [o.case_id for o in biggest_gaps(observations, 3)] == [
        "cal-003",
        "cal-002",
        "cal-001",
    ]


def test_equal_gaps_are_listed_by_case_id():
    observations = [_obs("cal-003", 5, 7), _obs("cal-001", 5, 3), _obs("cal-002", 5, 7)]
    assert [o.case_id for o in biggest_gaps(observations)] == [
        "cal-001",
        "cal-002",
        "cal-003",
    ]


def test_the_count_limits_the_list_and_is_five_by_default():
    observations = [_obs(f"cal-{n:03d}", 5, 5 + n * 0.1) for n in range(1, 9)]
    assert len(biggest_gaps(observations)) == 5
    assert len(biggest_gaps(observations, 20)) == 8
    assert biggest_gaps(observations, 0) == []
    assert biggest_gaps(observations, -2) == []
    assert biggest_gaps([]) == []


# ── how steady a person's own ratings are ────────────────────


def test_a_person_who_rates_the_same_way_twice_is_steady():
    first = {"cal-001": 4.0, "cal-002": 6.0, "cal-003": 9.0}
    s = consistency(first, dict(first))
    assert s.n == 3 and s.mean_error == 0.0 and s.within == 1.0
    assert s.pearson == pytest.approx(1.0)


def test_only_the_answers_rated_both_times_count_and_the_gap_is_second_minus_first():
    first = {"cal-001": 4.0, "cal-002": 6.0, "cal-003": 8.0, "cal-009": 1.0}
    second = {"cal-001": 5.0, "cal-002": 5.0, "cal-003": 9.0, "cal-010": 9.0}
    s = consistency(first, second)
    assert s.n == 3
    assert s.bias == pytest.approx(1 / 3)
    assert s.mean_error == pytest.approx(1.0)
    assert s.worst == 1.0


def test_consistency_uses_the_same_tolerance():
    first, second = {"a": 5.0, "b": 5.0}, {"a": 6.5, "b": 5.5}
    assert consistency(first, second).within == 0.5
    assert consistency(first, second, tolerance=2.0).within == 1.0


def test_nothing_in_common_gives_an_empty_summary():
    assert consistency({"a": 1.0}, {"b": 2.0}).n == 0
    assert consistency({}, {}).mean_error is None
