"""Add Telegram notification fields on users and user-scoped nfc_cards table.

Revision ID: 0002_telegram_and_nfc
Revises: 0001_initial_schema
Create Date: 2026-12-13 23:45:00
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0002_telegram_and_nfc"
down_revision: Union[str, None] = "0001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("users", sa.Column("telegram_chat_id", sa.String(length=64), nullable=True))
    op.add_column(
        "users",
        sa.Column(
            "telegram_alerts_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )

    op.create_table(
        "nfc_cards",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("uid", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=120), nullable=False),
        sa.Column("category", sa.String(length=24), nullable=False, server_default="ANIMAL"),
        sa.Column("prompt_hint", sa.Text(), nullable=False, server_default=""),
        sa.Column("sfx_id", sa.String(length=32), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", "uid", name="uq_nfc_cards_user_uid"),
        sa.CheckConstraint(
            "category IN ('ANIMAL', 'LETTER', 'STORY', 'HABIT')",
            name="ck_nfc_cards_category",
        ),
    )
    op.create_index("ix_nfc_cards_user_id", "nfc_cards", ["user_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_nfc_cards_user_id", table_name="nfc_cards")
    op.drop_table("nfc_cards")
    op.drop_column("users", "telegram_alerts_enabled")
    op.drop_column("users", "telegram_chat_id")
