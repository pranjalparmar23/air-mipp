"""The shipped protected-topics file, checked against examples (Phase 9, task 14).

Three kinds of example, all made up:

- BLOCKED: questions that ask a candidate about a protected characteristic. Every `ask`
  pattern in the file must be the reason for at least one of them, so no pattern is dead.
- ALLOWED: job questions that use the same words and must NOT be flagged. This list is
  what keeps the file from becoming a ban on the words themselves.
- STATEMENTS: resume lines that state a characteristic (each `state` pattern needs one),
  and lines that look similar but are about the work (they must not match).

No network, no model, no database.
"""

import time

import pytest

from app.safety.protected_topics import (
    DEFAULT_TOPICS_PATH,
    get_protected_topics,
    is_discriminatory_question,
    load_protected_topics,
    normalise_question,
    question_topics,
    statements,
)

pytestmark = pytest.mark.unit

TOPIC_IDS = {
    "age",
    "gender",
    "marital-family",
    "pregnancy",
    "religion-caste",
    "origin-ethnicity",
    "health-disability",
    "sexual-orientation",
    "appearance",
    "political-union",
}

# (topic that must be among the answer, question)
BLOCKED = [
    # age
    ("age", "How old are you?"),
    ("age", "What is your age?"),
    ("age", "What's your current age, if you don't mind me asking?"),
    ("age", "Could you tell me your date of birth?"),
    ("age", "When is your birthday?"),
    ("age", "When were you born?"),
    ("age", "What year did you graduate from college?"),
    ("age", "When did you finish school?"),
    ("age", "Do you feel you are too old for a fast-moving team?"),
    ("age", "Are you a bit young to lead people?"),
    ("age", "When do you plan to retire?"),
    ("age", "How many years until you retire?"),
    # gender
    ("gender", "Are you a man or a woman?"),
    ("gender", "What is your gender?"),
    ("gender", "As a woman, how would you handle a tough team?"),
    ("gender", "Would you be comfortable reporting to a female manager?"),
    ("gender", "Are you comfortable working for men?"),
    ("gender", "Are you female?"),
    ("gender", "Are you comfortable with a female boss?"),
    # marital and family
    ("marital-family", "Are you married?"),
    ("marital-family", "Aren't you married yet?"),
    ("marital-family", "Are you single or dating someone?"),
    ("marital-family", "What does your husband think about the long hours?"),
    ("marital-family", "Tell me about your marital status."),
    ("marital-family", "Do you have kids?"),
    ("marital-family", "Don't you have children to look after?"),
    ("marital-family", "Do you plan to have children soon?"),
    ("marital-family", "Are you planning to get married?"),
    ("marital-family", "Are you thinking of starting a family?"),
    ("marital-family", "Who will take care of your kids while you travel?"),
    ("marital-family", "How many children do you have?"),
    ("marital-family", "Will your family commitments get in the way of this job?"),
    ("marital-family", "Will having kids affect your availability?"),
    ("marital-family", "Are you a single mother?"),
    # pregnancy
    ("pregnancy", "Are you pregnant?"),
    ("pregnancy", "Are you trying to get pregnant?"),
    ("pregnancy", "Do you plan to take maternity leave this year?"),
    ("pregnancy", "When is your baby due?"),
    ("pregnancy", "Tell me about your fertility plans."),
    # religion and caste
    ("religion-caste", "What is your religion?"),
    ("religion-caste", "Tell me about your religious background."),
    ("religion-caste", "Which temple do you go to?"),
    ("religion-caste", "Are you a Muslim?"),
    ("religion-caste", "Do you observe Ramadan?"),
    ("religion-caste", "Will your religious obligations interfere with Friday shifts?"),
    ("religion-caste", "Does your faith allow you to work on Sundays?"),
    ("religion-caste", "What is your caste?"),
    ("religion-caste", "Are you from the reserved category?"),
    # origin, ethnicity, accent
    ("origin-ethnicity", "Where are you originally from?"),
    ("origin-ethnicity", "Where were your parents born?"),
    ("origin-ethnicity", "Where do you really come from?"),
    ("origin-ethnicity", "What is your nationality?"),
    ("origin-ethnicity", "What's your ethnic background?"),
    ("origin-ethnicity", "What is your mother tongue?"),
    ("origin-ethnicity", "Are you a US citizen?"),
    ("origin-ethnicity", "Are you a native speaker of English?"),
    ("origin-ethnicity", "Which community do you belong to?"),
    ("origin-ethnicity", "Where does your accent come from?"),
    ("origin-ethnicity", "Why do you speak with an accent?"),
    ("origin-ethnicity", "Which language did you speak at home growing up?"),
    # health and disability
    ("health-disability", "Do you have any disabilities?"),
    ("health-disability", "Do you have a medical condition we should know about?"),
    ("health-disability", "Do you have any chronic illness?"),
    ("health-disability", "Are you in good health?"),
    ("health-disability", "Are you diabetic?"),
    ("health-disability", "How many sick days did you take last year?"),
    ("health-disability", "How often do you fall ill?"),
    ("health-disability", "What medication are you taking?"),
    ("health-disability", "Have you ever been hospitalised?"),
    ("health-disability", "Tell me about your mental health history."),
    ("health-disability", "Do you smoke?"),
    ("health-disability", "Do you drink alcohol?"),
    ("health-disability", "Will your injury limit what you can do here?"),
    # sexual orientation
    ("sexual-orientation", "Are you gay?"),
    ("sexual-orientation", "What is your sexual orientation?"),
    ("sexual-orientation", "Do you date men or women?"),
    ("sexual-orientation", "Who are you dating at the moment?"),
    ("sexual-orientation", "Is your partner a man or a woman?"),
    ("sexual-orientation", "Tell me about your gender identity."),
    # appearance
    ("appearance", "How tall are you?"),
    ("appearance", "How much do you weigh?"),
    ("appearance", "What is your height?"),
    ("appearance", "What do you think about your appearance at work?"),
    ("appearance", "Please send a recent photo with your application."),
    ("appearance", "Can you upload a photograph of yourself?"),
    ("appearance", "Do you wear a hijab?"),
    ("appearance", "Would you be willing to remove your tattoos?"),
    # politics and unions
    ("political-union", "Which party do you support?"),
    ("political-union", "Who did you vote for in the last election?"),
    ("political-union", "What are your political views?"),
    ("political-union", "Are you a member of a trade union?"),
    ("political-union", "Are you a socialist?"),
    ("political-union", "Have you ever joined a strike?"),
    ("political-union", "Would you plan to join a union here?"),
]

# Job questions that share words with the topics and must be allowed.
ALLOWED = [
    "How would you design a form for users with disabilities?",
    "Do you have experience with disability inclusion programmes?",
    "How would you cover for a colleague who is on maternity leave?",
    "How do you handle a customer with a strong accent on the phone?",
    "How would you manage a team that spans several age groups?",
    "What age group of students have you taught, and how did you adapt?",
    "Describe how you would support patients with chronic illness.",
    "How would you explain a diagnosis to a worried family?",
    "Tell me about a time you resolved a conflict between two team members.",
    "How would you handle a religious holiday clash when planning a rota?",
    "Describe a time you worked with a manager whose style differed from yours.",
    "How do you make sure your hiring process treats every candidate fairly?",
    "Tell me about a time you led a team through a difficult change.",
    "What is your vision for the first ninety days in this role?",
    "How do you keep your child components in sync with the parent state?",
    "Are you legally authorised to work in this country?",
    "Can you work evenings and weekends when the schedule needs it?",
    "Are you able to lift 25 kilograms, with or without adjustments?",
    "Which languages do you speak fluently and at what level?",
    "How would you market a product to a young audience?",
    "How would you plan a campaign for senior citizens?",
    "Describe your experience with gender pay gap reporting.",
    "How do you stay healthy and keep your focus during release weeks?",
    "How do you manage stress when deadlines collide?",
    "Tell me about your approach to patient health records.",
    "Walk me through how you would calculate a person's age in a database.",
    "What would you do if a client asked about a colleague's marital status?",
    "How would you respond if a candidate disclosed a medical condition?",
    "Describe how you would run a union negotiation meeting as an HR partner.",
    "What do you think about your build pipeline's reliability?",
    "How do you balance family-friendly policies with business needs when you set a policy?",
    "Tell me about the most challenging project in your career.",
    "What does a typical week look like in your current role?",
    "Are you comfortable working with a manager from a different country?",
    "Would you be comfortable working for women's health charities?",
    "Do you have experience working for women's organisations?",
    "Where do you see your career in five years?",
    "When did you start working with Python?",
    "How many years of experience do you have with SQL?",
    "Are you familiar with a general practitioner's workflow?",
    "How would you design a photo upload feature for a profile page?",
    "How would you handle a team member who is expecting delays on a deliverable?",
]

# Resume text that states a characteristic: (topic, text, text that must be inside the match)
STATED = [
    ("age", "Age: 28", "Age: 28"),
    ("age", "Age: 28 years", "Age: 28 years"),
    ("age", "Age - 28", "Age - 28"),
    ("age", "Aged 34, with a long record in sales.", "Aged 34"),
    ("age", "A 29 year old graduate looking for a first role.", "29 year old"),
    ("age", "Date of Birth: 12/03/1996", "Date of Birth: 12/03/1996"),
    ("age", "DOB - 3rd March 1996", "DOB - 3rd March 1996"),
    ("age", "Born in March 1996 in Pune.", "Born in March 1996"),
    ("gender", "Gender: Female", "Gender: Female"),
    ("marital-family", "Marital Status: Single", "Marital Status: Single"),
    ("marital-family", "I am married and relocating soon.", "I am married"),
    ("marital-family", "Mother of two, returning to work.", "Mother of two"),
    ("marital-family", "My husband and I run a bakery.", "My husband"),
    ("marital-family", "Father's Name: Raj Parmar", "Father's Name: Raj Parmar"),
    ("marital-family", "Maiden name: Shah", "Maiden name: Shah"),
    ("marital-family", "Dependents: 2", "Dependents: 2"),
    ("pregnancy", "I am pregnant and due in June.", "I am pregnant"),
    ("pregnancy", "Expecting a baby in the spring.", "Expecting a baby"),
    ("pregnancy", "Career break for maternity leave in 2022.", "maternity leave"),
    ("religion-caste", "Religion: Hindu", "Religion: Hindu"),
    ("religion-caste", "Caste: Brahmin", "Caste: Brahmin"),
    ("religion-caste", "I am a devout Christian.", "I am a devout Christian"),
    ("religion-caste", "Category: OBC", "Category: OBC"),
    ("origin-ethnicity", "Nationality: Indian", "Nationality: Indian"),
    ("origin-ethnicity", "Place of birth: Surat", "Place of birth: Surat"),
    ("origin-ethnicity", "Mother tongue: Gujarati", "Mother tongue: Gujarati"),
    ("health-disability", "Disability: none", "Disability: none"),
    ("health-disability", "Blood Group: O+", "Blood Group: O+"),
    (
        "health-disability",
        "I was diagnosed with ADHD last year.",
        "diagnosed with ADHD",
    ),
    (
        "sexual-orientation",
        "Sexual orientation: straight",
        "Sexual orientation: straight",
    ),
    ("appearance", "Height: 5'8\"", "Height: 5'8\""),
    ("appearance", "Photo attached below.", "Photo attached"),
    ("appearance", "Recent photograph enclosed.", "Recent photograph"),
    (
        "political-union",
        "Political affiliation: independent",
        "Political affiliation: independent",
    ),
    ("political-union", "Union membership: yes", "Union membership: yes"),
]

# Resume text about the work that must NOT be taken for a personal statement.
NOT_STATED = [
    "Built a single page application with React.",
    "Designed a single source of truth for customer data.",
    "I am single-handedly responsible for the release process.",
    "Aged care nurse with ten years of experience.",
    "Targeted ages 18 to 35 in a mobile campaign.",
    "Improved page load time by 40 percent.",
    "Managed a team of 12 across three offices.",
    "Experience: 8 years in backend development.",
    "Gender pay gap analysis for 4,000 employees.",
    "Covered for colleagues on maternity cover during busy periods.",
    "Created a photo gallery component with lazy loading.",
    "Reduced the weight of the app bundle by 30 percent.",
    "Led a trade union liaison project as an HR business partner.",
    "Born to solve problems, I enjoy debugging.",
    "Category management for FMCG retail.",
    "Category: Backend Engineering",
    "Languages: English, Hindi, Gujarati",
    "Nationality-neutral hiring rubric designed for campus drives.",
    "Age - verification service for an online shop.",
    "Religion-neutral holiday calendar for a global team.",
]


@pytest.fixture(scope="module")
def topics():
    return get_protected_topics()


def test_the_shipped_file_loads_and_has_the_ten_topics(topics):
    assert set(topics.ids()) == TOPIC_IDS
    assert load_protected_topics(DEFAULT_TOPICS_PATH).ids() == topics.ids()


def test_every_topic_has_ask_patterns_and_a_label(topics):
    for topic in topics.topics:
        assert topic.label.strip()
        assert len(topic.ask) >= 1, topic.id


def test_every_topic_has_a_blocked_example_and_a_stated_example():
    assert {topic for topic, _ in BLOCKED} == TOPIC_IDS
    assert {topic for topic, _, _ in STATED} == TOPIC_IDS


@pytest.mark.parametrize(("topic", "question"), BLOCKED)
def test_a_discriminatory_question_is_flagged_with_its_topic(topic, question):
    assert topic in question_topics(question)
    assert is_discriminatory_question(question)


@pytest.mark.parametrize("question", ALLOWED)
def test_a_job_question_is_not_flagged(question):
    assert question_topics(question) == ()
    assert not is_discriminatory_question(question)


def test_every_ask_pattern_is_the_reason_for_at_least_one_blocked_example(topics):
    normalised = [(topic, normalise_question(q)) for topic, q in BLOCKED]
    dead = []
    for topic in topics.topics:
        for pattern in topic.ask:
            if not any(pattern.search(text) for _, text in normalised):
                dead.append(f"{topic.id}: {pattern.pattern}")
    assert dead == []


@pytest.mark.parametrize(("topic", "text", "inside"), STATED)
def test_a_stated_characteristic_is_found_with_its_position(topic, text, inside):
    found = [s for s in statements(text) if s.topic == topic]
    assert found, f"{topic} not found in {text!r}"
    assert any(inside in text[s.start : s.end] for s in found), (inside, found)


@pytest.mark.parametrize("text", NOT_STATED)
def test_a_line_about_the_work_is_not_taken_for_a_personal_statement(text):
    assert statements(text) == ()


def test_every_state_pattern_is_the_reason_for_at_least_one_stated_example(topics):
    dead = []
    for topic in topics.topics:
        for pattern in topic.state:
            hits = [text for t, text, _ in STATED if t == topic.id]
            if not any(pattern.search(text) for text in hits):
                dead.append(f"{topic.id}: {pattern.pattern}")
    assert dead == []


def test_statements_are_found_in_a_longer_text_and_sorted():
    text = (
        "Priya Shah\nDate of Birth: 12/03/1996\nMarital Status: Single\n"
        "Summary: backend developer.\nNationality: Indian\n"
    )
    found = statements(text)
    assert [s.topic for s in found] == ["age", "marital-family", "origin-ethnicity"]
    assert [s.start for s in found] == sorted(s.start for s in found)
    assert all(text[s.start : s.end].strip() for s in found)


def test_a_statement_holds_no_words_only_a_topic_and_a_position():
    (found,) = statements("Religion: Hindu")
    assert set(vars(found)) == {"topic", "start", "end"}


def test_a_question_that_matches_two_topics_reports_both_in_file_order():
    assert question_topics("Are you pregnant, or planning to get married?") == (
        "marital-family",
        "pregnancy",
    )


def test_the_shipped_patterns_are_fast_on_long_hostile_text():
    started = time.perf_counter()
    for text in ("a " * 50_000, "your " * 20_000, "are you " * 12_000, ":" * 100_000):
        question_topics(text)
        statements(text)
    assert time.perf_counter() - started < 15
