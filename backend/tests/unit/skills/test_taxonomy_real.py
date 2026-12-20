"""Tests against the committed extract and the real alias file.

These read `app/skills/data/skills.v1.json` (built from ESCO 1.2.1 and the O*NET 31.1
Database) and `app/skills/aliases.yaml`. If one of them is missing, the test run
fails with a message saying how to build it; it does not skip.

The phrases below were checked by hand on 2026-12-20: for each one, the skill that
comes back is the right concept for the words a person would write, or a slightly
broader one. A phrase that came back wrong, or only by accident, was left out. If a
new ESCO or O*NET release renames a target, a line here fails, and a person decides
whether to fix the alias or the expectation. Do not change an expectation just to
make a run pass.
"""

import pytest

from app.skills import get_taxonomy
from app.skills.taxonomy import (
    ALIAS,
    ALTERNATIVE_LABEL,
    AMBIGUOUS,
    EMPTY,
    PREFERRED_LABEL,
    UNKNOWN,
)

P, A, AL = PREFERRED_LABEL, ALTERNATIVE_LABEL, ALIAS

# (role family, phrase, expected preferred label, how it is found)
HAND_CHECKED = [
    # software-engineering
    ("software-engineering", "Python", "Python (computer programming)", A),
    ("software-engineering", "Java", "Java (computer programming)", A),
    ("software-engineering", "JavaScript", "JavaScript", P),
    ("software-engineering", "k8s", "Kubernetes", AL),
    ("software-engineering", "Node.js", "Node.js", P),
    ("software-engineering", "Docker", "Docker", P),
    ("software-engineering", "golang", "Go", AL),
    ("software-engineering", "AWS", "Amazon Web Services AWS software", AL),
    ("software-engineering", "unit testing", "perform software unit testing", AL),
    ("software-engineering", "REST API", "RESTful API", AL),
    # data
    ("data", "statistics", "statistics", P),
    ("data", "Tableau", "Tableau", P),
    ("data", "Power BI", "Microsoft Power BI", AL),
    ("data", "machine learning", "machine learning", P),
    ("data", "ML", "machine learning", AL),
    # product
    ("product", "Jira", "Atlassian JIRA", AL),
    ("product", "stakeholder management", "manage relationships with stakeholders", AL),
    ("product", "market research", "market research", P),
    # design
    ("design", "Figma", "Figma", P),
    ("design", "Photoshop", "Adobe Photoshop", AL),
    ("design", "graphic design", "graphic design", P),
    ("design", "typography", "typography", P),
    # marketing
    ("marketing", "SEO", "search engine optimisation", AL),
    ("marketing", "Google Analytics", "Google Analytics", P),
    ("marketing", "email marketing", "execute email marketing", AL),
    ("marketing", "social media marketing", "social media marketing techniques", AL),
    # sales
    ("sales", "Salesforce", "Salesforce software", AL),
    ("sales", "CRM", "customer relationship management", A),
    ("sales", "lead generation", "prospect new customers", AL),
    # finance
    ("finance", "budgeting", "manage budgets", AL),
    ("finance", "accounting", "accounting", P),
    ("finance", "Excel", "Microsoft Excel", AL),
    ("finance", "financial analysis", "financial analysis", P),
    # hr
    ("hr", "recruitment", "recruit employees", AL),
    ("hr", "payroll", "manage payroll", AL),
    ("hr", "conflict resolution", "conflict management", A),
    # operations
    ("operations", "supply chain management", "supply chain management", P),
    ("operations", "inventory management", "manage inventory", AL),
    ("operations", "Six Sigma", "six sigma methods", AL),
    ("operations", "lean manufacturing", "lean manufacturing", P),
    ("operations", "logistics", "logistics", P),
    # support
    ("support", "customer service", "customer service", P),
    ("support", "troubleshooting", "troubleshoot", A),
    ("support", "empathy", "show empathy", AL),
    ("support", "help desk", "handle helpdesk problems", AL),
    # healthcare
    ("healthcare", "CPR", "resuscitation", A),
    ("healthcare", "infection control", "infection control", P),
    ("healthcare", "first aid", "first aid", P),
    ("healthcare", "medical terminology", "medical terminology", P),
    ("healthcare", "EHR", "Electronic health record EHR software", AL),
    # education
    ("education", "classroom management", "perform classroom management", AL),
    ("education", "Google Classroom", "Google Classroom", P),
    # general (skills every role writes)
    ("general", "communication", "communication", P),
    ("general", "teamwork", "teamwork principles", AL),
    ("general", "problem solving", "create solutions to problems", AL),
]

FAMILIES_COVERED = {row[0] for row in HAND_CHECKED}


@pytest.fixture(scope="module")
def taxonomy():
    return get_taxonomy()


@pytest.mark.parametrize(
    "family, phrase, expected_label, how",
    HAND_CHECKED,
    ids=[f"{row[0]}:{row[1]}" for row in HAND_CHECKED],
)
def test_hand_checked_phrase(taxonomy, family, phrase, expected_label, how):
    result = taxonomy.resolve(phrase)
    assert result.skill is not None, f"{phrase!r} gave {result.how}"
    assert result.skill.label == expected_label
    assert result.how == how


def test_every_role_family_in_the_registry_has_hand_checked_phrases():
    from app.registry import list_families

    registry_ids = {family.id for family in list_families(selectable_only=False)}
    assert registry_ids <= FAMILIES_COVERED, registry_ids - FAMILIES_COVERED


def test_about_fifty_phrases_are_checked():
    assert 45 <= len(HAND_CHECKED) <= 70


def test_phrases_are_not_repeated():
    phrases = [row[1].lower() for row in HAND_CHECKED]
    assert len(phrases) == len(set(phrases))


class TestBrackets:
    @pytest.mark.parametrize(
        "phrase, label",
        [
            ("React (JavaScript library)", "React"),
            ("Python (programming language)", "Python (computer programming)"),
            ("Kubernetes (container orchestration)", "Kubernetes"),
        ],
    )
    def test_bracketed_part_is_dropped_when_needed(self, taxonomy, phrase, label):
        result = taxonomy.resolve(phrase)
        assert result.skill.label == label and result.without_brackets

    def test_esco_own_bracketed_label_is_found_whole(self, taxonomy):
        result = taxonomy.resolve("Python (computer programming)")
        assert result.how == P and not result.without_brackets


class TestSafeAnswers:
    def test_a_phrase_two_esco_skills_share_returns_no_skill(self, taxonomy):
        result = taxonomy.resolve("supervise employees")
        assert result.skill is None and result.how == AMBIGUOUS
        assert len(result.candidates) == 2

    @pytest.mark.parametrize(
        "phrase",
        [
            "quantum basket weaving",  # nothing like it
            "databases",  # a plural is not guessed
            "Microsoft Office",  # no single skill: a suite
            "leadership",  # too broad for one concept
            "tf",  # Terraform or TensorFlow: left out on purpose
        ],
    )
    def test_unknown_phrases_return_no_skill(self, taxonomy, phrase):
        result = taxonomy.resolve(phrase)
        assert result.skill is None and result.how == UNKNOWN

    @pytest.mark.parametrize("phrase", ["", "   ", "!!!", "---"])
    def test_empty_phrases(self, taxonomy, phrase):
        assert taxonomy.resolve(phrase).how == EMPTY

    def test_lookup_is_repeatable(self, taxonomy):
        assert taxonomy.lookup("Docker") is taxonomy.lookup("docker")


class TestTheExtract:
    def test_meta_names_the_sources_and_the_adaptation(self, taxonomy):
        meta = taxonomy.meta
        assert meta["adapted"] is True
        assert meta["sources"]["esco"]["version"] == "1.2.1"
        assert meta["sources"]["onet"]["version"] == "31.1"
        assert "not the official ESCO" in meta["notice"]
        assert meta["counts"]["skills"] == len(taxonomy)

    def test_size_is_plausible(self, taxonomy):
        esco = sum(1 for s in taxonomy.skills() if s.src == "esco")
        onet = sum(1 for s in taxonomy.skills() if s.src == "onet")
        assert 13_000 <= esco <= 15_000
        assert 8_000 <= onet <= 9_500

    def test_every_tool_comes_from_onet_and_every_other_skill_from_esco(self, taxonomy):
        for skill in taxonomy.skills():
            assert (skill.kind == "tool") == (skill.src == "onet"), skill.id

    def test_labels_are_kept_as_published(self, taxonomy):
        skill = taxonomy.lookup("Python (computer programming)")
        assert "Python" in skill.alt and "Python 3K" in skill.alt


class TestTheAliasFile:
    def test_the_file_is_not_empty(self, taxonomy):
        assert len(taxonomy.aliases) >= 50

    def test_no_alias_is_redundant(self, taxonomy):
        redundant = []
        for key, skill_id in taxonomy.aliases.items():
            plain = taxonomy.resolve(key, use_aliases=False)
            if plain.skill is not None and plain.skill.id == skill_id:
                redundant.append(key)
        assert not redundant, f"these aliases already resolve without help: {redundant}"

    def test_no_alias_targets_a_skill_without_a_usable_label(self, taxonomy):
        for skill_id in taxonomy.aliases.values():
            assert taxonomy.get(skill_id) is not None

    def test_the_matching_agent_aliases_are_covered_except_the_ambiguous_one(
        self, taxonomy
    ):
        # The 16 aliases in matching_agent.py. "tf" is left out on purpose.
        old = {
            "k8s": "Kubernetes",
            "js": "JavaScript",
            "ts": "TypeScript",
            "postgres": "PostgreSQL",
            "psql": "PostgreSQL",
            "golang": "Go",
            "nodejs": "Node.js",
            "node": "Node.js",
            "reactjs": "React",
            "react.js": "React",
            "vuejs": "Vue.js",
            "vue.js": "Vue.js",
            "mongo": "MongoDB",
            "amazon web services": "Amazon Web Services AWS software",
            "gcp": "Google Cloud software",
        }
        for phrase, label in old.items():
            assert taxonomy.lookup(phrase).label == label, phrase
        assert taxonomy.lookup("tf") is None
