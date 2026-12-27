"""The notice that goes with every hiring recommendation (Phase 9, task 14).

A HIRE / CONSIDER / REJECT verdict is a suggestion for a recruiter. It comes from a resume
match score and a mock interview score, and either can be wrong. Nothing in the app acts on
it: it is not stored, it does not move a candidate, it does not send a message. This text
travels with the verdict in the API response so that any client shows it, not only our own
screen. See docs/architecture/universal-interviews.md, Decision 14.

The screen shows its own translated text (`review.decisionNotice`, English and Hindi); this
one is for API clients and is always English.
"""

DECISION_SUPPORT_NOTICE = (
    "This is decision support, not a decision. It is built from a resume match score and "
    "a mock interview score, and either can be wrong. A person must review the candidate "
    "and make the final call. Do not use it alone to reject anyone."
)
