"""save how each interview was set up

Revision ID: b84f1c6d3a29
Revises: c9e4a7d12f05
Create Date: 2026-12-22 21:00:00.000000

Adds one nullable column to interview_sessions: the set-up of the interview (role
family, level, interview type, number of questions, language and voice, as ids and
numbers). Rows that already exist keep NULL, which the app reads as the default
interview: the one it ran before this column existed.
"""

from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "b84f1c6d3a29"
down_revision: Union[str, None] = "c9e4a7d12f05"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "interview_sessions",
        sa.Column("config", postgresql.JSON(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("interview_sessions", "config")
