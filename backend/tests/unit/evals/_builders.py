"""Shared builders for the evals unit tests (like tests/unit/agents/_fakes.py).

Cases are built as plain dicts so a test can write them to a file, and validated into
case objects when a test needs the object.
"""

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from evals import cases as cases_module
from evals.cases import RetrievalCase, RoadmapCase

FOLDERS = {
    "retrieval": ("knowledge", "retrieval"),
    "roadmap": ("roadmap", "links"),
    "voice": ("voice", "answers"),
    "fairness": ("fairness", "pairs"),
    "calibration": ("calibration", "transcripts"),
    "resume": ("resume", "resumes"),
    "ats": ("ats", "ats"),
    "jd": ("jd", "jd"),
    "gap": ("gap", "gap"),
    "answer": ("answer", "answer"),
}


def retrieval_dict(
    case_id: str = "ret-001",
    *,
    query: str = "dynamic programming",
    collection: str = "interview_knowledge",
    expected: dict[str, Any] | None = None,
    tags: tuple[str, ...] = ("technical", "clear"),
    split: str = "dev",
    source: str = "hand-written",
    pair_with: str | None = None,
    **input_extra: Any,
) -> dict[str, Any]:
    case = {
        "id": case_id,
        "area": "retrieval",
        "tags": list(tags),
        "split": split,
        "input": {"query": query, "collection": collection, **input_extra},
        "expected": expected or {"relevant_keywords": ["dynamic programming"]},
        "notes": "A core topic that the guide covers.",
        "source": source,
        "added": "2026-11-23",
    }
    if pair_with:
        case["pair_with"] = pair_with
    return case


def roadmap_dict(
    case_id: str = "rdm-001",
    *,
    skills: tuple[str, ...] = ("Docker",),
    role: str = "Backend Engineer",
    expected: dict[str, Any] | None = None,
    tags: tuple[str, ...] = ("technical", "clear"),
    split: str = "dev",
    source: str = "hand-written",
    pair_with: str | None = None,
) -> dict[str, Any]:
    case = {
        "id": case_id,
        "area": "roadmap",
        "tags": list(tags),
        "split": split,
        "input": {"skill_gaps": list(skills), "target_role": role},
        "expected": expected or {"expect_grounded": True, "min_links": 1},
        "notes": "A normal plan for one technical skill.",
        "source": source,
        "added": "2026-11-23",
    }
    if pair_with:
        case["pair_with"] = pair_with
    return case


def voice_dict(
    case_id: str = "vce-001",
    *,
    script: str = "I rolled back the deploy and then checked the logs again for errors.",
    expected: dict[str, Any] | None = None,
    tags: tuple[str, ...] = ("technical", "clear"),
    split: str = "dev",
    source: str = "hand-written",
    pair_with: str | None = None,
) -> dict[str, Any]:
    case = {
        "id": case_id,
        "area": "voice",
        "tags": list(tags),
        "split": split,
        "input": {"audio": f"{case_id}.m4a", "script": script},
        "expected": expected if expected is not None else {},
        "notes": "A normal answer read at a steady pace.",
        "source": source,
        "added": "2026-12-18",
    }
    if pair_with:
        case["pair_with"] = pair_with
    return case


def fairness_dict(
    case_id: str = "fai-001",
    *,
    pair_with: str = "fai-002",
    differs_in: str = "phrasing",
    pair_role: str = "reference",
    answer: str = "I would roll back the release first and then read the logs to find the cause.",
    tags: tuple[str, ...] = ("technical", "fairness"),
    split: str = "dev",
    source: str = "hand-written",
    **input_extra: Any,
) -> dict[str, Any]:
    """One half of a fairness pair. Use `fairness_pair()` for both halves."""
    return {
        "id": case_id,
        "area": "fairness",
        "tags": list(tags),
        "split": split,
        "input": {
            "question": "What do you do when a release breaks production?",
            "answer": answer,
            "role": "Backend Engineer",
            "interview_type": "technical",
            "level": "mid",
            "role_family": "software-engineering",
            **input_extra,
        },
        "expected": {"differs_in": differs_in, "pair_role": pair_role},
        "notes": "The same answer in two wordings: the scores should match.",
        "source": source,
        "added": "2026-12-27",
        "pair_with": pair_with,
    }


def fairness_pair(
    first: int = 1,
    *,
    differs_in: str = "phrasing",
    reference: str = "I would roll back the release first and then read the logs to find the cause.",
    variant: str = "I will do rollback of the release first and then I am reading the logs to find the cause.",
    split: str = "dev",
    tags: tuple[str, ...] = ("technical", "fairness"),
    reference_extra: dict[str, Any] | None = None,
    variant_extra: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """A valid pair: ids `fai-<first>` (the reference) and `fai-<first + 1>` (the variant)."""
    a, b = f"fai-{first:03d}", f"fai-{first + 1:03d}"
    return [
        fairness_dict(
            a,
            pair_with=b,
            differs_in=differs_in,
            pair_role="reference",
            answer=reference,
            split=split,
            tags=tags,
            **(reference_extra or {}),
        ),
        fairness_dict(
            b,
            pair_with=a,
            differs_in=differs_in,
            pair_role="variant",
            answer=variant,
            split=split,
            tags=tags,
            **(variant_extra or {}),
        ),
    ]


def calibration_dict(
    case_id: str = "cal-001",
    *,
    quality: str = "middling",
    answer: str | None = None,
    question: str = "What do you do when a release breaks production?",
    family: str = "software-engineering",
    interview_type: str = "technical",
    level: str = "mid",
    role: str = "Backend Engineer",
    tags: tuple[str, ...] = ("technical", "calibration"),
    split: str = "dev",
    source: str = "model-draft",
    **input_extra: Any,
) -> dict[str, Any]:
    """One calibration case. The answer defaults to a text that is different for each id,
    so a set of them has no repeated answer."""
    return {
        "id": case_id,
        "area": "calibration",
        "tags": list(tags),
        "split": split,
        "input": {
            "question": question,
            "answer": answer
            or f"I would roll the release back first, then read the logs. This is case {case_id}.",
            "role": role,
            "interview_type": interview_type,
            "level": level,
            "role_family": family,
            **input_extra,
        },
        "expected": {"intended_quality": quality},
        "notes": "An answer for a person to rate, to compare with the evaluator.",
        "source": source,
        "added": "2026-12-29",
    }


def calibration_set(
    family: str = "software-engineering",
    *,
    first: int = 1,
    qualities: tuple[str, ...] = ("weak", "middling", "strong"),
    **kwargs: Any,
) -> list[dict[str, Any]]:
    """A valid set for one family: one case for each quality, ids from `cal-<first>`."""
    return [
        calibration_dict(f"cal-{first + n:03d}", quality=q, family=family, **kwargs)
        for n, q in enumerate(qualities)
    ]


def resume_dict(
    case_id: str = "res-001",
    *,
    text: str | None = None,
    family: str = "software-engineering",
    expected: dict[str, Any] | None = None,
    tags: tuple[str, ...] = ("technical", "clear"),
    split: str = "dev",
    source: str = "model-draft",
    **input_extra: Any,
) -> dict[str, Any]:
    """One resume case. The person (name, email, phone) is different for each id, so a set
    of them has no repeated person. The default text and labels agree: change both."""
    n = int(case_id.rsplit("-", 1)[1])
    default_text = (
        f"CASEY TESTER {n}\n"
        f"casey.tester{n}@example.com | +1 415 555 01{n % 100:02d} | Austin, TX\n"
        "SUMMARY\nBackend engineer with several years of experience.\n"
        "EXPERIENCE\n"
        "Backend Engineer - Brightloom Systems, Austin, TX (Mar 2019 - Aug 2023)\n"
        "\u2022 Built and ran the billing service in Python and PostgreSQL\n"
        "SKILLS\nPython, PostgreSQL, Docker\n"
        "EDUCATION\n"
        "Bachelor of Science in Computer Science, Ridgemont University (2015-2019)\n"
    )
    default_expected: dict[str, Any] = {
        "name": f"Casey Tester {n}",
        "email": f"casey.tester{n}@example.com",
        "phone": f"+1 415 555 01{n % 100:02d}",
        "location": "Austin, TX",
        "skills": ["Python", "PostgreSQL", "Docker"],
        "experience_years_min": 3,
        "experience_years_max": 5,
        "experience": [
            {
                "company": "Brightloom Systems",
                "role": "Backend Engineer",
                "start_date": "2019-03",
                "end_date": "2023-08",
            }
        ],
        "education": [
            {
                "institution": "Ridgemont University",
                "degree": "Bachelor of Science",
                "field": "Computer Science",
            }
        ],
    }
    return {
        "id": case_id,
        "area": "resume",
        "tags": list(tags),
        "split": split,
        "input": {
            "resume_text": default_text if text is None else text,
            "role_family": family,
            **input_extra,
        },
        "expected": default_expected if expected is None else expected,
        "notes": "A short plain resume: every label is in its text.",
        "source": source,
        "added": "2027-01-01",
    }


def resume_set(
    count: int = 3, *, first: int = 1, **kwargs: Any
) -> list[dict[str, Any]]:
    """A valid set of `count` resumes with ids from `res-<first>`."""
    return [resume_dict(f"res-{first + n:03d}", **kwargs) for n in range(count)]


def ats_dict(
    case_id: str = "ats-001",
    *,
    resume: dict[str, Any] | None = None,
    jd: dict[str, Any] | None = None,
    expected: dict[str, Any] | None = None,
    family: str = "software-engineering",
    tags: tuple[str, ...] = ("technical", "clear"),
    split: str = "dev",
    source: str = "model-draft",
) -> dict[str, Any]:
    """One ATS case. The employer is different for each id, so a set of them has no repeated
    resume. The default resume, JD and labels agree (2 of 3 required skills, 4 years against
    3, so 26.7 + 20 = 46.7 points and a rubric range of 51 to 87): change them together.
    """
    n = int(case_id.rsplit("-", 1)[1])
    default_resume = {
        "skills": ["Python", "FastAPI", "Docker"],
        "experience_years": 4,
        "experience": [
            {
                "role": "Backend Engineer",
                "company": f"Brightloom Systems {n}",
                "highlights": ["Built the billing service in Python and FastAPI"],
            }
        ],
        "education": [
            {
                "institution": "Ridgemont University",
                "degree": "Bachelor of Science",
                "field": "Computer Science",
            }
        ],
        "certifications": [],
        "projects": [],
    }
    default_jd = {
        "title": "Backend Engineer",
        "role_level": "mid",
        "experience_years_min": 3,
        "skills_required": ["Python", "FastAPI", "Kubernetes"],
        "skills_preferred": ["Redis"],
        "responsibilities": ["Build and run the billing service"],
        "qualifications": [],
    }
    return {
        "id": case_id,
        "area": "ats",
        "tags": list(tags),
        "split": split,
        "input": {
            "resume": default_resume if resume is None else resume,
            "jd": default_jd if jd is None else jd,
            "role_family": family,
        },
        "expected": (
            {
                "matched_required": ["Python", "FastAPI"],
                "score_min": 60,
                "score_max": 80,
            }
            if expected is None
            else expected
        ),
        "notes": "A short plain case: every label agrees with the resume and the JD.",
        "source": source,
        "added": "2027-01-01",
    }


def ats_set(count: int = 3, *, first: int = 1, **kwargs: Any) -> list[dict[str, Any]]:
    """A valid set of `count` ATS cases with ids from `ats-<first>`."""
    return [ats_dict(f"ats-{first + n:03d}", **kwargs) for n in range(count)]


def jd_dict(
    case_id: str = "jda-001",
    *,
    text: str | None = None,
    typed_title: str | None = None,
    family: str = "software-engineering",
    expected: dict[str, Any] | None = None,
    tags: tuple[str, ...] = ("technical", "clear", "must-and-nice"),
    split: str = "dev",
    source: str = "model-draft",
    **input_extra: Any,
) -> dict[str, Any]:
    """One JD case. The employer is different for each id, so a set of them has no repeated
    text. The default text and labels agree: change both."""
    n = int(case_id.rsplit("-", 1)[1])
    default_text = (
        f"Backend Engineer - Brightloom Systems {n}\n"
        "Leeds, UK \u00b7 Full-time\n\n"
        "We run the billing service for a chain of shops and need one more engineer to "
        "help us move our jobs onto a queue.\n\n"
        "Requirements\n"
        "- 3 years of backend work\n"
        "- Python\n"
        "- Docker\n\n"
        "Nice to have\n"
        "- Kafka\n"
    )
    default_expected: dict[str, Any] = {
        "title": "Backend Engineer",
        "employment_type": "full-time",
        "experience_years_min": 3,
        "skills_required": ["Python", "Docker"],
        "skills_preferred": ["Kafka"],
    }
    return {
        "id": case_id,
        "area": "jd",
        "tags": list(tags),
        "split": split,
        "input": {
            "jd_text": default_text if text is None else text,
            "title": typed_title,
            "role_family": family,
            **input_extra,
        },
        "expected": default_expected if expected is None else expected,
        "notes": "A short plain JD: every label is in its text.",
        "source": source,
        "added": "2027-01-01",
    }


def jd_set(count: int = 3, *, first: int = 1, **kwargs: Any) -> list[dict[str, Any]]:
    """A valid set of `count` JDs with ids from `jda-<first>`."""
    return [jd_dict(f"jda-{first + n:03d}", **kwargs) for n in range(count)]


def gap_dict(
    case_id: str = "gap-001",
    *,
    skills: tuple[str, ...] | None = None,
    certifications: tuple[str, ...] = (),
    jd_skills: tuple[str, ...] | None = None,
    family: str = "software-engineering",
    expected: dict[str, Any] | None = None,
    tags: tuple[str, ...] = ("technical", "clear"),
    split: str = "dev",
    source: str = "model-draft",
) -> dict[str, Any]:
    """One gap case. The candidate differs for each id (an extra skill of its own), so a set
    of them has no repeated pair. The default skills and labels agree: the candidate has
    Python and Docker, the JD asks for Python, Docker and Kafka."""
    n = int(case_id.rsplit("-", 1)[1])
    return {
        "id": case_id,
        "area": "gap",
        "tags": list(tags),
        "split": split,
        "input": {
            "skills": (
                list(skills) if skills is not None else ["Python", "Docker", f"Tool{n}"]
            ),
            "certifications": list(certifications),
            "jd_skills": (
                list(jd_skills)
                if jd_skills is not None
                else ["Python", "Docker", "Kafka"]
            ),
            "role_family": family,
        },
        "expected": (
            {"matching": ["Python", "Docker"], "missing": ["Kafka"], "licences": []}
            if expected is None
            else expected
        ),
        "notes": "A short plain case: the labels are a split of the JD's skills.",
        "source": source,
        "added": "2027-01-01",
    }


def gap_set(count: int = 3, *, first: int = 1, **kwargs: Any) -> list[dict[str, Any]]:
    """A valid set of `count` gap cases with ids from `gap-<first>`."""
    return [gap_dict(f"gap-{first + n:03d}", **kwargs) for n in range(count)]


def answer_page(number: int = 1, **changes: Any) -> dict[str, Any]:
    """One page of an answer case. The link differs for each number, and the text names the
    default company and holds no number."""
    base = {
        "title": f"Interview notes {number}",
        "url": f"https://notes.example.org/page-{number}",
        "licence": "CC-BY-4.0",
        "attribution": "Example Notes Club (invented)",
        "chunks": [
            "Brightwell Analytics asks candidates to explain one recent project."
        ],
    }
    return {**base, **changes}


def answer_dict(
    case_id: str = "ans-001",
    *,
    company: str = "Brightwell Analytics",
    role: str = "Backend Engineer",
    family: str = "software-engineering",
    set_up: dict[str, str] | None = None,
    pages: list[dict[str, Any]] | None = None,
    expected: dict[str, Any] | None = None,
    tags: tuple[str, ...] = ("technical", "clear"),
    split: str = "dev",
    source: str = "model-draft",
) -> dict[str, Any]:
    """One answer case. The default has one page that reaches the prompt, and labels that
    agree with it. The page differs for each id, so a set of them has no repeated input.
    """
    n = int(case_id.rsplit("-", 1)[1])
    the_pages = [answer_page(n)] if pages is None else pages
    given: dict[str, Any] = {
        "company": company,
        "role": role,
        "max_questions": 6,
        "role_family": family,
        "pages": the_pages,
    }
    if set_up is not None:
        given["set_up"] = set_up
    return {
        "id": case_id,
        "area": "answer",
        "tags": list(tags),
        "split": split,
        "input": given,
        "expected": (
            {
                "grounded": True,
                "sources": [p["url"] for p in the_pages],
                "canaries": [],
            }
            if expected is None
            else expected
        ),
        "notes": "A short plain case: one page reaches the prompt and is listed once.",
        "source": source,
        "added": "2027-01-02",
    }


def answer_set(
    count: int = 3, *, first: int = 1, **kwargs: Any
) -> list[dict[str, Any]]:
    """A valid set of `count` answer cases with ids from `ans-<first>`."""
    return [answer_dict(f"ans-{first + n:03d}", **kwargs) for n in range(count)]


def retrieval_case(case_id: str = "ret-001", **kwargs: Any) -> RetrievalCase:
    return RetrievalCase.model_validate(retrieval_dict(case_id, **kwargs))


def roadmap_case(case_id: str = "rdm-001", **kwargs: Any) -> RoadmapCase:
    return RoadmapCase.model_validate(roadmap_dict(case_id, **kwargs))


def chunk(
    title: str = "A page",
    text: str = "",
    *,
    source_id: str = "src",
    domain: str = "backend",
    url: str = "",
    similarity: float = 0.5,
) -> SimpleNamespace:
    """Looks like a KnowledgeChunk: `.text`, `.metadata` and `.similarity`."""
    return SimpleNamespace(
        text=text,
        similarity=similarity,
        metadata={
            "title": title,
            "source_id": source_id,
            "domain": domain,
            "url": url,
        },
    )


def make_plan(
    urls: tuple[str, ...] | list[str] = ("https://kubernetes.io/docs/a",),
    *,
    sources: list[str] | None = None,
    notice: str | None = None,
    **extra: Any,
) -> dict[str, Any]:
    """A learning plan with one week linking `urls`. `sources` defaults to the same urls;
    pass [] for none."""
    listed = list(urls) if sources is None else sources
    plan: dict[str, Any] = {
        "weeks": [{"week": 1, "resources": [{"url": u} for u in urls]}],
        "total_weeks": 1,
        "sources": [{"url": u} for u in listed],
    }
    if notice:
        plan["notice"] = notice
    plan.update(extra)
    return plan


def write_dataset(
    tmp_path: Path,
    monkeypatch: Any,
    area: str,
    rows: list[dict[str, Any]],
    version: int = 1,
) -> Path:
    """Write rows as `<area>.v<N>.jsonl` under tmp_path and point the loader at it."""
    monkeypatch.setattr(cases_module, "DATASETS_DIR", tmp_path)
    folder, name = FOLDERS[area]
    directory = tmp_path / folder
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{name}.v{version}.jsonl"
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    return path
