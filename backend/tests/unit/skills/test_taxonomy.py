"""Unit tests for app/skills/taxonomy.py, on small invented extracts.

These tests never read the real extract or the real alias file; see
test_taxonomy_real.py for those. Each test writes its own tiny files.
"""

import gzip
import json
from pathlib import Path

import pytest

from app.skills import taxonomy as tax
from app.skills.normalise import NORMALISE_VERSION
from app.skills.taxonomy import (
    ALIAS,
    ALTERNATIVE_LABEL,
    AMBIGUOUS,
    EMPTY,
    PREFERRED_LABEL,
    UNKNOWN,
    SkillTaxonomyError,
    Taxonomy,
    load_taxonomy,
)

UUID_A = "esco:00000000-0000-4000-8000-00000000000a"
UUID_B = "esco:00000000-0000-4000-8000-00000000000b"
UUID_C = "esco:00000000-0000-4000-8000-00000000000c"


def entry(skill_id, label, alt=(), **extra):
    src = skill_id.split(":")[0]
    data = {
        "id": skill_id,
        "label": label,
        "alt": list(alt),
        "src": src,
        "kind": "skill",
        "reuse": None,
    }
    data.update(extra)
    return data


def write_extract(tmp_path, skills, *, meta=None, name="skills.json"):
    document_meta = {
        "format_version": 1,
        "normalise_version": NORMALISE_VERSION,
        "adapted": True,
        "sources": {},
        "counts": {"skills": len(skills)},
    }
    document_meta.update(meta or {})
    path = tmp_path / name
    path.write_text(
        json.dumps({"meta": document_meta, "skills": skills}), encoding="utf-8"
    )
    return path


def write_aliases(tmp_path, body, name="aliases.yaml"):
    path = tmp_path / name
    path.write_text(body, encoding="utf-8")
    return path


EMPTY_ALIASES = "version: 1\naliases:\n  'zzz placeholder': 'Placeholder'\n"


def make(tmp_path, skills, aliases=None):
    """Load a taxonomy from invented files. `aliases` is a dict, or None for a harmless list."""
    skills = [*skills, entry("onet:placeholder", "Placeholder")]
    data = write_extract(tmp_path, skills)
    if aliases is None:
        aliases = {"zzz placeholder": "Placeholder"}
    body = "version: 1\naliases:\n" + "".join(
        f"  {json.dumps(k)}: {json.dumps(v)}\n" for k, v in aliases.items()
    )
    return load_taxonomy(data, write_aliases(tmp_path, body))


# ---------------------------------------------------------------------------
# Loading the extract
# ---------------------------------------------------------------------------


class TestLoadExtract:
    def test_loads_skills_and_meta(self, tmp_path):
        data = write_extract(tmp_path, [entry(UUID_A, "manage staff", ["lead staff"])])
        taxonomy = load_taxonomy(
            data,
            write_aliases(
                tmp_path, EMPTY_ALIASES.replace("Placeholder", "manage staff")
            ),
        )
        assert len(taxonomy) == 1 and UUID_A in taxonomy
        skill = taxonomy.get(UUID_A)
        assert skill.label == "manage staff" and skill.alt == ("lead staff",)
        assert skill.src == "esco" and skill.kind == "skill"
        assert taxonomy.meta["format_version"] == 1
        assert taxonomy.get("esco:missing") is None

    def test_tool_fields_are_read(self, tmp_path):
        tool = entry(
            "onet:excel",
            "Excel",
            kind="tool",
            categories=["Spreadsheet software"],
            hot=True,
            in_demand=True,
            occupations=7,
        )
        taxonomy = make(tmp_path, [tool])
        skill = taxonomy.get("onet:excel")
        assert skill.categories == ("Spreadsheet software",)
        assert skill.hot and skill.in_demand and skill.occupations == 7

    def test_gzip_file_is_read(self, tmp_path):
        plain = write_extract(tmp_path, [entry(UUID_A, "Placeholder")])
        packed = tmp_path / "skills.json.gz"
        packed.write_bytes(gzip.compress(plain.read_bytes()))
        aliases = write_aliases(tmp_path, EMPTY_ALIASES)
        assert len(load_taxonomy(packed, aliases)) == 1

    def test_missing_file_says_how_to_build_it(self, tmp_path):
        with pytest.raises(SkillTaxonomyError, match="build_skills_taxonomy"):
            load_taxonomy(
                tmp_path / "nope.json", write_aliases(tmp_path, EMPTY_ALIASES)
            )

    def test_not_json(self, tmp_path):
        path = tmp_path / "skills.json"
        path.write_text("{ nope", encoding="utf-8")
        with pytest.raises(SkillTaxonomyError, match="cannot be read"):
            load_taxonomy(path, write_aliases(tmp_path, EMPTY_ALIASES))

    @pytest.mark.parametrize("document", [[], {"meta": {}}, {"skills": []}])
    def test_wrong_shape(self, tmp_path, document):
        path = tmp_path / "skills.json"
        path.write_text(json.dumps(document), encoding="utf-8")
        with pytest.raises(SkillTaxonomyError, match="'meta' and 'skills'"):
            load_taxonomy(path, write_aliases(tmp_path, EMPTY_ALIASES))

    def test_unsupported_format_version(self, tmp_path):
        data = write_extract(tmp_path, [entry(UUID_A, "x")], meta={"format_version": 2})
        with pytest.raises(SkillTaxonomyError, match="format_version"):
            load_taxonomy(data, write_aliases(tmp_path, EMPTY_ALIASES))

    def test_stale_text_rules_ask_for_a_rebuild(self, tmp_path):
        data = write_extract(
            tmp_path,
            [entry(UUID_A, "x")],
            meta={"normalise_version": NORMALISE_VERSION + 1},
        )
        with pytest.raises(SkillTaxonomyError, match="Rebuild the extract"):
            load_taxonomy(data, write_aliases(tmp_path, EMPTY_ALIASES))

    def test_empty_skill_list(self, tmp_path):
        data = write_extract(tmp_path, [])
        with pytest.raises(SkillTaxonomyError, match="no skills"):
            load_taxonomy(data, write_aliases(tmp_path, EMPTY_ALIASES))

    def test_skills_must_be_a_list(self, tmp_path):
        path = tmp_path / "skills.json"
        path.write_text(
            json.dumps(
                {
                    "meta": {
                        "format_version": 1,
                        "normalise_version": NORMALISE_VERSION,
                    },
                    "skills": {},
                }
            ),
            encoding="utf-8",
        )
        with pytest.raises(SkillTaxonomyError, match="must be a list"):
            load_taxonomy(path, write_aliases(tmp_path, EMPTY_ALIASES))

    def test_duplicate_id(self, tmp_path):
        data = write_extract(tmp_path, [entry(UUID_A, "one"), entry(UUID_A, "two")])
        with pytest.raises(SkillTaxonomyError, match="twice"):
            load_taxonomy(data, write_aliases(tmp_path, EMPTY_ALIASES))

    @pytest.mark.parametrize("missing", ["id", "label", "alt", "src"])
    def test_missing_field(self, tmp_path, missing):
        bad = entry(UUID_A, "x")
        del bad[missing]
        data = write_extract(tmp_path, [bad])
        with pytest.raises(SkillTaxonomyError, match=missing):
            load_taxonomy(data, write_aliases(tmp_path, EMPTY_ALIASES))

    def test_id_must_match_source(self, tmp_path):
        bad = entry(UUID_A, "x")
        bad["src"] = "onet"
        data = write_extract(tmp_path, [bad])
        with pytest.raises(SkillTaxonomyError, match="does not match source"):
            load_taxonomy(data, write_aliases(tmp_path, EMPTY_ALIASES))

    def test_label_without_usable_text(self, tmp_path):
        data = write_extract(tmp_path, [entry(UUID_A, "!!!")])
        with pytest.raises(SkillTaxonomyError, match="no usable label"):
            load_taxonomy(data, write_aliases(tmp_path, EMPTY_ALIASES))

    def test_alt_must_be_a_list_of_text(self, tmp_path):
        bad = entry(UUID_A, "x")
        bad["alt"] = "not a list"
        data = write_extract(tmp_path, [bad])
        with pytest.raises(SkillTaxonomyError, match="list of text"):
            load_taxonomy(data, write_aliases(tmp_path, EMPTY_ALIASES))


# ---------------------------------------------------------------------------
# Resolving a phrase
# ---------------------------------------------------------------------------


class TestResolve:
    def test_preferred_label(self, tmp_path):
        taxonomy = make(tmp_path, [entry(UUID_A, "Manage Staff")])
        result = taxonomy.resolve("manage staff")
        assert result.how == PREFERRED_LABEL and result.skill.id == UUID_A

    def test_alternative_label(self, tmp_path):
        taxonomy = make(tmp_path, [entry(UUID_A, "Manage Staff", ["lead the team"])])
        result = taxonomy.resolve("Lead the Team")
        assert result.how == ALTERNATIVE_LABEL and result.skill.id == UUID_A

    @pytest.mark.parametrize("phrase", ["CI-CD", "ci/cd", "Ci  Cd", "ci_cd", "CI CD."])
    def test_dashes_slashes_and_case_do_not_matter(self, tmp_path, phrase):
        taxonomy = make(tmp_path, [entry(UUID_A, "ci cd")])
        assert taxonomy.lookup(phrase).id == UUID_A

    def test_plurals_are_not_matched(self, tmp_path):
        taxonomy = make(tmp_path, [entry(UUID_A, "database")])
        assert taxonomy.resolve("databases").how == UNKNOWN

    def test_unknown(self, tmp_path):
        taxonomy = make(tmp_path, [entry(UUID_A, "x skill")])
        result = taxonomy.resolve("something else")
        assert (
            result.skill is None
            and result.how == UNKNOWN
            and result.key == "something else"
        )

    @pytest.mark.parametrize("phrase", ["", "   ", "!!!", "++"])
    def test_empty_phrases(self, tmp_path, phrase):
        taxonomy = make(tmp_path, [entry(UUID_A, "x skill")])
        assert taxonomy.resolve(phrase).how == EMPTY and taxonomy.lookup(phrase) is None

    def test_two_skills_with_the_same_preferred_label_tie(self, tmp_path):
        taxonomy = make(tmp_path, [entry(UUID_A, "sql"), entry(UUID_B, "SQL")])
        result = taxonomy.resolve("sql")
        assert result.skill is None and result.how == AMBIGUOUS
        assert result.candidates == (UUID_A, UUID_B)

    def test_two_skills_sharing_an_alternative_label_tie(self, tmp_path):
        taxonomy = make(
            tmp_path,
            [entry(UUID_A, "one", ["shared"]), entry(UUID_B, "two", ["shared"])],
        )
        assert taxonomy.resolve("shared").how == AMBIGUOUS

    def test_a_preferred_label_beats_another_skills_alternative_label(self, tmp_path):
        taxonomy = make(
            tmp_path, [entry(UUID_A, "ethics"), entry(UUID_B, "morality", ["ethics"])]
        )
        result = taxonomy.resolve("ethics")
        assert result.how == PREFERRED_LABEL and result.skill.id == UUID_A

    def test_a_skill_whose_alt_repeats_its_own_label_is_not_a_tie(self, tmp_path):
        taxonomy = make(tmp_path, [entry(UUID_A, "python", ["Python"])])
        assert taxonomy.lookup("python").id == UUID_A

    def test_the_same_skill_under_two_labels_is_not_a_tie(self, tmp_path):
        taxonomy = make(tmp_path, [entry(UUID_A, "one", ["same thing", "Same-Thing"])])
        assert taxonomy.resolve("same thing").skill.id == UUID_A

    def test_candidates_are_sorted_ids(self, tmp_path):
        taxonomy = make(
            tmp_path,
            [entry(UUID_C, "tie"), entry(UUID_A, "tie"), entry(UUID_B, "tie")],
        )
        assert taxonomy.resolve("tie").candidates == (UUID_A, UUID_B, UUID_C)


class TestBrackets:
    def test_bracketed_part_is_dropped_when_nothing_matched(self, tmp_path):
        taxonomy = make(tmp_path, [entry("onet:react", "React", kind="tool")])
        result = taxonomy.resolve("React (JavaScript library)")
        assert result.skill.id == "onet:react"
        assert result.without_brackets is True and result.how == PREFERRED_LABEL

    def test_whole_phrase_is_tried_first(self, tmp_path):
        taxonomy = make(
            tmp_path,
            [entry(UUID_A, "Python (computer programming)"), entry(UUID_B, "python")],
        )
        result = taxonomy.resolve("Python (computer programming)")
        assert result.skill.id == UUID_A and result.without_brackets is False

    def test_a_tie_on_the_whole_phrase_is_not_rescued(self, tmp_path):
        taxonomy = make(
            tmp_path,
            [entry(UUID_A, "sql (a)"), entry(UUID_B, "sql (a)"), entry(UUID_C, "sql")],
        )
        result = taxonomy.resolve("sql (a)")
        assert result.how == AMBIGUOUS and result.skill is None

    def test_a_tie_after_dropping_the_brackets_is_reported(self, tmp_path):
        taxonomy = make(tmp_path, [entry(UUID_A, "sql"), entry(UUID_B, "sql")])
        result = taxonomy.resolve("sql (databases)")
        assert result.how == AMBIGUOUS and result.without_brackets is True

    def test_nothing_after_dropping_the_brackets_stays_unknown(self, tmp_path):
        taxonomy = make(tmp_path, [entry(UUID_A, "x skill")])
        result = taxonomy.resolve("something (else)")
        assert result.how == UNKNOWN and result.without_brackets is False

    def test_a_phrase_that_is_only_brackets(self, tmp_path):
        taxonomy = make(tmp_path, [entry(UUID_A, "x skill")])
        assert taxonomy.resolve("(just brackets)").how == UNKNOWN


class TestAliases:
    def test_alias_points_at_a_skill_by_preferred_label(self, tmp_path):
        taxonomy = make(
            tmp_path,
            [entry("onet:k", "Kubernetes", kind="tool")],
            {"k8s": "kubernetes"},
        )
        result = taxonomy.resolve("K8S")
        assert result.how == ALIAS and result.skill.id == "onet:k"

    def test_alias_points_at_a_skill_by_id(self, tmp_path):
        taxonomy = make(
            tmp_path, [entry(UUID_A, "one"), entry(UUID_B, "one")], {"uno": UUID_B}
        )
        assert taxonomy.lookup("uno").id == UUID_B

    def test_alias_beats_a_label(self, tmp_path):
        taxonomy = make(
            tmp_path,
            [entry(UUID_A, "ms excel"), entry(UUID_B, "Microsoft Excel")],
            {"ms excel": "Microsoft Excel"},
        )
        result = taxonomy.resolve("ms excel")
        assert result.how == ALIAS and result.skill.id == UUID_B

    def test_alias_settles_a_tie(self, tmp_path):
        taxonomy = make(
            tmp_path,
            [entry(UUID_A, "sql"), entry(UUID_B, "sql")],
            {"sql": UUID_A},
        )
        assert taxonomy.resolve("sql").skill.id == UUID_A
        assert taxonomy.resolve("sql", use_aliases=False).how == AMBIGUOUS

    def test_alias_match_ignores_case_and_dashes(self, tmp_path):
        taxonomy = make(
            tmp_path,
            [entry(UUID_A, "Problem Handling")],
            {"Problem-Solving": "Problem Handling"},
        )
        assert taxonomy.lookup("problem solving").id == UUID_A

    def test_aliases_property_is_a_copy(self, tmp_path):
        taxonomy = make(tmp_path, [entry(UUID_A, "one")], {"uno": "one"})
        copy = taxonomy.aliases
        copy.clear()
        assert taxonomy.aliases == {"uno": UUID_A}

    def test_use_aliases_false_skips_them(self, tmp_path):
        taxonomy = make(tmp_path, [entry(UUID_A, "one")], {"uno": "one"})
        assert taxonomy.resolve("uno", use_aliases=False).how == UNKNOWN

    def test_alias_is_found_after_dropping_brackets(self, tmp_path):
        taxonomy = make(tmp_path, [entry(UUID_A, "Kubernetes")], {"k8s": "Kubernetes"})
        result = taxonomy.resolve("k8s (container orchestration)")
        assert result.how == ALIAS and result.without_brackets is True


class TestAliasFileRules:
    def load(self, tmp_path, body, skills=None):
        skills = (
            skills
            if skills is not None
            else [entry(UUID_A, "one"), entry(UUID_B, "one"), entry(UUID_C, "two")]
        )
        return load_taxonomy(
            write_extract(tmp_path, skills), write_aliases(tmp_path, body)
        )

    def test_missing_aliases_file(self, tmp_path):
        data = write_extract(tmp_path, [entry(UUID_A, "one")])
        with pytest.raises(SkillTaxonomyError, match="aliases file not found"):
            load_taxonomy(data, tmp_path / "nope.yaml")

    def test_invalid_yaml(self, tmp_path):
        with pytest.raises(SkillTaxonomyError, match="not valid YAML"):
            self.load(tmp_path, "version: 1\naliases: [unclosed")

    def test_must_be_a_mapping(self, tmp_path):
        with pytest.raises(SkillTaxonomyError, match="must be a mapping"):
            self.load(tmp_path, "- just\n- a list\n")

    def test_wrong_version(self, tmp_path):
        with pytest.raises(SkillTaxonomyError, match="version must be 1"):
            self.load(tmp_path, "version: 2\naliases:\n  a: two\n")

    @pytest.mark.parametrize(
        "body",
        ["version: 1\n", "version: 1\naliases: {}\n", "version: 1\naliases: [a]\n"],
    )
    def test_aliases_must_be_a_non_empty_mapping(self, tmp_path, body):
        with pytest.raises(SkillTaxonomyError, match="non-empty 'aliases' mapping"):
            self.load(tmp_path, body)

    @pytest.mark.parametrize("pair", ["a: 5", "a: [two]", "a: ''", "a:"])
    def test_target_must_be_text(self, tmp_path, pair):
        with pytest.raises(SkillTaxonomyError, match="must map text to text"):
            self.load(tmp_path, f"version: 1\naliases:\n  {pair}\n")

    def test_repeated_key_is_refused(self, tmp_path):
        with pytest.raises(SkillTaxonomyError, match="repeats the key"):
            self.load(tmp_path, "version: 1\naliases:\n  a: two\n  a: two\n")

    def test_same_alias_after_normalising_is_refused(self, tmp_path):
        body = (
            "version: 1\naliases:\n  'Problem Solving': two\n  'problem-solving': two\n"
        )
        with pytest.raises(SkillTaxonomyError, match="same after normalising"):
            self.load(tmp_path, body)

    def test_alias_with_no_usable_text(self, tmp_path):
        with pytest.raises(SkillTaxonomyError, match="no usable text"):
            self.load(tmp_path, "version: 1\naliases:\n  '!!!': two\n")

    def test_unknown_target_label(self, tmp_path):
        with pytest.raises(
            SkillTaxonomyError, match="no skill has the preferred label"
        ):
            self.load(tmp_path, "version: 1\naliases:\n  a: nothing\n")

    def test_target_label_shared_by_two_skills_asks_for_an_id(self, tmp_path):
        with pytest.raises(SkillTaxonomyError, match="give the id instead"):
            self.load(tmp_path, "version: 1\naliases:\n  a: one\n")

    def test_unknown_target_id(self, tmp_path):
        with pytest.raises(SkillTaxonomyError, match="no skill has the id"):
            self.load(
                tmp_path,
                "version: 1\naliases:\n  a: 'esco:00000000-0000-4000-8000-ffffffffffff'\n",
            )

    def test_target_is_matched_on_preferred_labels_only(self, tmp_path):
        skills = [entry(UUID_A, "one", ["only an alt label"])]
        with pytest.raises(
            SkillTaxonomyError, match="no skill has the preferred label"
        ):
            self.load(
                tmp_path, "version: 1\naliases:\n  a: only an alt label\n", skills
            )


# ---------------------------------------------------------------------------
# Many phrases, and the shared instance
# ---------------------------------------------------------------------------


def test_map_skills_keeps_order_and_repeats(tmp_path):
    taxonomy = make(tmp_path, [entry(UUID_A, "one"), entry(UUID_B, "two")])
    results = taxonomy.map_skills(["two", "nothing", "one", "TWO"])
    assert [r.skill.id if r.skill else None for r in results] == [
        UUID_B,
        None,
        UUID_A,
        UUID_B,
    ]
    assert [r.how for r in results] == [
        PREFERRED_LABEL,
        UNKNOWN,
        PREFERRED_LABEL,
        PREFERRED_LABEL,
    ]


def test_map_skills_accepts_any_iterable(tmp_path):
    taxonomy = make(tmp_path, [entry(UUID_A, "one")])
    assert len(taxonomy.map_skills(p for p in ["one", "two"])) == 2


def test_skills_iterator_lists_every_skill(tmp_path):
    taxonomy = make(tmp_path, [entry(UUID_A, "one"), entry(UUID_B, "two")])
    assert {s.id for s in taxonomy.skills()} == {UUID_A, UUID_B, "onet:placeholder"}


def test_taxonomy_can_be_built_without_aliases():
    skill = tax._skill_from_entry(entry(UUID_A, "one"))
    assert Taxonomy({}, [skill]).lookup("one") is skill


def test_shared_taxonomy_is_loaded_once_and_used_by_the_helpers(tmp_path, monkeypatch):
    taxonomy = make(tmp_path, [entry(UUID_A, "one")], {"uno": "one"})
    calls = []

    def fake_load():
        calls.append(1)
        return taxonomy

    monkeypatch.setattr(tax, "load_taxonomy", fake_load)
    tax.get_taxonomy.cache_clear()
    try:
        assert tax.lookup_skill("uno").id == UUID_A
        assert tax.resolve_skill("one").how == PREFERRED_LABEL
        assert [r.how for r in tax.map_skills(["one", "zzz"])] == [
            PREFERRED_LABEL,
            UNKNOWN,
        ]
        assert len(calls) == 1
    finally:
        tax.get_taxonomy.cache_clear()


def test_error_type_is_a_value_error():
    assert issubclass(SkillTaxonomyError, ValueError)


def test_default_paths_sit_next_to_the_module():
    assert (
        tax.DEFAULT_DATA_PATH == Path(tax.__file__).parent / "data" / "skills.v1.json"
    )
    assert tax.DEFAULT_ALIASES_PATH == Path(tax.__file__).parent / "aliases.yaml"
