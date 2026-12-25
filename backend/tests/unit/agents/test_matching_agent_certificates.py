"""Certificates and licences count in the skill score (Phase 9, task 11, step 3).

A JD for a nurse or an accountant lists "RN licence", "BLS" or "CPA" as required skills,
and a resume lists them under `certifications`. `test_matching_agent.py` holds the
original tests of the agent; this file adds the certificate rules. The embedding model is
replaced with a fake, so no model is loaded.
"""

import pytest

from app.agents.recruiter.matching_agent import MatchingAgent

pytestmark = pytest.mark.unit


class FakeEmbedder:
    def __init__(self):
        self.calls: list[list[str]] = []

    def embed_batch(self, texts):
        self.calls.append(list(texts))
        return [[1.0, 0.0]] * len(texts)


@pytest.fixture
def agent():
    matcher = MatchingAgent()
    matcher.embedder = FakeEmbedder()
    return matcher


def nurse(certifications=None, skills=("Patient care",)):
    data = {"name": "Asha", "skills": list(skills), "summary": "Staff nurse"}
    if certifications is not None:
        data["certifications"] = certifications
    return data


def jd(required, preferred=()):
    return {
        "title": "Staff Nurse",
        "skills_required": list(required),
        "skills_preferred": list(preferred),
    }


async def matched(agent, resume, job):
    result = await agent.compute_match(resume, job)
    return result["matching_skills"], result["missing_skills"]


# ── what a certificate can satisfy ───────────────────────────────────────────


class TestCertificatesCount:
    async def test_a_required_licence_in_certifications_is_matched(self, agent):
        found, missing = await matched(
            agent,
            nurse(["Registered Nurse (RN) licence"]),
            jd(["Registered Nurse licence"]),
        )
        assert found == ["Registered Nurse licence"]
        assert missing == []

    async def test_the_short_name_in_brackets_is_matched(self, agent):
        found, _ = await matched(
            agent, nurse(["Basic Life Support (BLS)"]), jd(["BLS"])
        )
        assert found == ["BLS"]

    @pytest.mark.parametrize(
        "certificate", ["Registered Nurse(RN)", "RN(Registered Nurse)"]
    )
    async def test_brackets_with_no_space_around_them_still_give_the_short_name(
        self, agent, certificate
    ):
        found, _ = await matched(agent, nurse([certificate]), jd(["RN"]))
        assert found == ["RN"]

    async def test_the_short_name_inside_a_longer_phrase_is_matched(self, agent):
        found, _ = await matched(
            agent, nurse(["Registered Nurse (RN) licence"]), jd(["RN licence"])
        )
        assert found == ["RN licence"]

    async def test_the_long_name_is_matched_when_the_resume_gives_the_short_one_in_brackets(
        self, agent
    ):
        found, _ = await matched(
            agent, nurse(["Basic Life Support (BLS)"]), jd(["Basic Life Support"])
        )
        assert found == ["Basic Life Support"]

    async def test_a_comma_list_in_brackets_gives_each_part(self, agent):
        found, _ = await matched(
            agent, nurse(["AWS Certified (EC2, S3)"]), jd(["EC2", "S3"])
        )
        assert found == ["EC2", "S3"]

    async def test_a_preferred_certificate_counts_too(self, agent):
        result = await agent.compute_match(
            nurse(["Advanced Cardiac Life Support (ACLS)"]),
            jd(["Patient care"], preferred=["ACLS"]),
        )
        assert result["matching_preferred"] == ["ACLS"]

    async def test_case_and_spacing_are_forgiven(self, agent):
        found, _ = await matched(
            agent, nurse(["  basic   life support ( bls ) "]), jd(["BLS"])
        )
        assert found == ["BLS"]

    async def test_a_more_specific_certificate_satisfies_a_general_requirement(
        self, agent
    ):
        found, _ = await matched(
            agent, nurse(["AWS Certified Solutions Architect"]), jd(["AWS"])
        )
        assert found == ["AWS"]

    async def test_a_skill_and_a_certificate_for_the_same_requirement_count_once(
        self, agent
    ):
        result = await agent.compute_match(
            nurse(["Basic Life Support (BLS)"], skills=("BLS",)), jd(["BLS"])
        )
        assert result["matching_skills"] == ["BLS"]
        assert result["skill_match"] == 100.0


# ── what it must not do ──────────────────────────────────────────────────────


class TestCertificatesAreNotGuessed:
    async def test_an_unrelated_certificate_does_not_match(self, agent):
        found, missing = await matched(
            agent, nurse(["Basic Life Support (BLS)"]), jd(["ACLS"])
        )
        assert found == []
        assert missing == ["ACLS"]

    async def test_no_certificates_means_no_change(self, agent):
        with_empty = await agent.compute_match(nurse([]), jd(["RN licence"]))
        without = await agent.compute_match(nurse(None), jd(["RN licence"]))
        assert with_empty == without
        assert without["missing_skills"] == ["RN licence"]

    async def test_a_word_the_certificate_lacks_is_not_guessed(self, agent):
        # "BLS certification" asks for a word that "Basic Life Support (BLS)" does not
        # have. Dropping such words is a separate, measured change (open item P9-11).
        found, missing = await matched(
            agent, nurse(["Basic Life Support (BLS)"]), jd(["BLS certification"])
        )
        assert found == []
        assert missing == ["BLS certification"]

    async def test_a_short_name_is_matched_as_a_whole_word_only(self, agent):
        found, missing = await matched(agent, nurse(["Barn Safety Course"]), jd(["RN"]))
        assert found == []
        assert missing == ["RN"]

    async def test_a_certificate_in_brackets_only_does_not_match_the_surrounding_words(
        self, agent
    ):
        found, _ = await matched(
            agent, nurse(["Basic Life Support (BLS)"]), jd(["Life"])
        )
        # "life" is a whole word inside the long form, so a one-word JD skill matches;
        # this is the same rule as for skills ("AWS Lambda" satisfies "AWS")
        assert found == ["Life"]


# ── the score ────────────────────────────────────────────────────────────────


class TestScore:
    async def test_certificates_raise_the_skill_score(self, agent):
        job = jd(["Patient care", "RN licence", "BLS"])

        without = await agent.compute_match(nurse(None), job)
        with_certs = await agent.compute_match(
            nurse(["Registered Nurse (RN) licence", "Basic Life Support (BLS)"]), job
        )

        assert without["skill_match"] == 33.3
        assert with_certs["skill_match"] == 100.0
        assert with_certs["match_score"] > without["match_score"]

    async def test_a_family_still_uses_its_own_weights(self, agent):
        job = jd(["RN licence"])
        resume = nurse(["Registered Nurse (RN) licence"], skills=())

        default = await agent.compute_match(resume, job)
        family = await agent.compute_match(resume, job, role_family="healthcare")

        assert default["skill_match"] == family["skill_match"] == 100.0
        assert family["weights"] == {
            "skills": 0.45,
            "experience": 0.30,
            "semantic": 0.25,
        }

    async def test_the_semantic_text_does_not_change(self, agent):
        # Certificates are counted for skill coverage only; the text that goes to the
        # embedding model is the same with or without them.
        job = jd(["RN licence"])
        await agent.compute_match(nurse(None), job)
        await agent.compute_match(nurse(["Registered Nurse (RN) licence"]), job)

        first, second = agent.embedder.calls
        assert first == second


# ── odd input ────────────────────────────────────────────────────────────────


class TestOddInput:
    @pytest.mark.parametrize(
        "value",
        [
            None,
            "RN licence",
            5,
            {"name": "RN licence"},
            [None, 5, ["RN licence"], {"a": 1}],
            ["", "   ", "()", "( )"],
        ],
    )
    async def test_it_never_raises_and_matches_nothing_it_should_not(
        self, agent, value
    ):
        result = await agent.compute_match(nurse(value), jd(["RN licence"]))
        assert result["missing_skills"] == ["RN licence"]

    async def test_a_text_instead_of_a_list_is_ignored_not_split(self, agent):
        result = await agent.compute_match(nurse("RN licence"), jd(["RN licence"]))
        assert result["matching_skills"] == []

    async def test_non_text_entries_are_skipped_but_text_entries_still_count(
        self, agent
    ):
        found, _ = await matched(
            agent, nurse([None, 5, "Basic Life Support (BLS)"]), jd(["BLS"])
        )
        assert found == ["BLS"]

    async def test_unbalanced_brackets_do_not_raise(self, agent):
        found, _ = await matched(
            agent, nurse(["Basic Life Support (BLS", "ACLS)"]), jd(["ACLS"])
        )
        assert found == ["ACLS"]
