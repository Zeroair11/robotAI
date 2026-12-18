"""Initial EduBot AI schema (10 tables with UUID PK and user_id scoping).

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-09 15:10:00
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0001_initial_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("full_name", sa.String(length=120), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False, server_default="PARENT"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)

    op.create_table(
        "refresh_tokens",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_refresh_tokens_user_id", "refresh_tokens", ["user_id"], unique=False)
    op.create_index("ix_refresh_tokens_token_hash", "refresh_tokens", ["token_hash"], unique=True)

    op.create_table(
        "children",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("age", sa.Integer(), nullable=False),
        sa.Column("age_group", sa.String(length=10), nullable=False),
        sa.Column("avatar_color", sa.String(length=20), nullable=False, server_default="#6366F1"),
        sa.Column("interests", sa.JSON(), nullable=False),
        sa.Column("default_mode", sa.String(length=32), nullable=False, server_default="storyteller"),
        sa.Column("daily_limit_minutes", sa.Integer(), nullable=False, server_default="30"),
        sa.Column("quiet_hours", sa.JSON(), nullable=False),
        sa.Column("blocked_keywords", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("age >= 2 AND age <= 7", name="ck_children_age_range"),
        sa.CheckConstraint("daily_limit_minutes >= 5 AND daily_limit_minutes <= 120", name="ck_children_daily_limit"),
    )
    op.create_index("ix_children_user_id", "children", ["user_id"], unique=False)

    op.create_table(
        "devices",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=True),
        sa.Column("child_id", sa.Uuid(as_uuid=True), sa.ForeignKey("children.id", ondelete="SET NULL"), nullable=True),
        sa.Column("mac_address", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False, server_default="EduBot"),
        sa.Column("chip_model", sa.String(length=32), nullable=False, server_default="esp32s3"),
        sa.Column("board_profile", sa.String(length=48), nullable=False, server_default="esp32s3-n16r8"),
        sa.Column("firmware_version", sa.String(length=32), nullable=False, server_default="1.0.0"),
        sa.Column("activation_code", sa.String(length=12), nullable=True),
        sa.Column("is_activated", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("is_simulator", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("volume_percent", sa.Integer(), nullable=False, server_default="60"),
        sa.Column("current_mode", sa.String(length=32), nullable=False, server_default="storyteller"),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="offline"),
        sa.Column("emotion", sa.String(length=24), nullable=False, server_default="happy"),
        sa.Column("battery_percent", sa.Integer(), nullable=False, server_default="100"),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("volume_percent >= 0 AND volume_percent <= 75", name="ck_devices_volume_cap"),
    )
    op.create_index("ix_devices_mac_address", "devices", ["mac_address"], unique=True)
    op.create_index("ix_devices_user_id", "devices", ["user_id"], unique=False)
    op.create_index("ix_devices_activation_code", "devices", ["activation_code"], unique=False)

    op.create_table(
        "provider_configs",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("asr_provider", sa.String(length=48), nullable=False, server_default="gemini_direct_audio"),
        sa.Column("llm_provider", sa.String(length=48), nullable=False, server_default="gemini"),
        sa.Column("llm_model", sa.String(length=64), nullable=False, server_default="gemini-2.5-flash"),
        sa.Column("tts_provider", sa.String(length=48), nullable=False, server_default="edge_tts"),
        sa.Column("tts_voice", sa.String(length=64), nullable=False, server_default="vi-VN-HoaiMyNeural"),
        sa.Column("speech_rate", sa.String(length=16), nullable=False, server_default="-10%"),
        sa.Column("api_key_encrypted", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", name="uq_provider_configs_user_id"),
    )
    op.create_index("ix_provider_configs_user_id", "provider_configs", ["user_id"], unique=False)

    op.create_table(
        "conversations",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("child_id", sa.Uuid(as_uuid=True), sa.ForeignKey("children.id", ondelete="CASCADE"), nullable=False),
        sa.Column("device_id", sa.Uuid(as_uuid=True), sa.ForeignKey("devices.id", ondelete="SET NULL"), nullable=True),
        sa.Column("mode", sa.String(length=32), nullable=False, server_default="storyteller"),
        sa.Column("duration_seconds", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_conversations_user_id", "conversations", ["user_id"], unique=False)
    op.create_index("ix_conversations_child_id", "conversations", ["child_id"], unique=False)

    op.create_table(
        "messages",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column(
            "conversation_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("conversations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("role", sa.String(length=24), nullable=False),
        sa.Column("content_masked", sa.Text(), nullable=False),
        sa.Column("safety_flag", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("safety_reason", sa.String(length=120), nullable=True),
        sa.Column("mood_tag", sa.String(length=24), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_messages_user_id", "messages", ["user_id"], unique=False)
    op.create_index("ix_messages_conversation_id", "messages", ["conversation_id"], unique=False)
    op.create_index("ix_messages_safety_flag", "messages", ["safety_flag"], unique=False)

    op.create_table(
        "learning_progress",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("child_id", sa.Uuid(as_uuid=True), sa.ForeignKey("children.id", ondelete="CASCADE"), nullable=False),
        sa.Column("mode", sa.String(length=32), nullable=False),
        sa.Column("stars_earned", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("vocabulary_words", sa.JSON(), nullable=False),
        sa.Column("sessions_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_minutes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("child_id", "mode", name="uq_learning_progress_child_mode"),
    )
    op.create_index("ix_learning_progress_user_id", "learning_progress", ["user_id"], unique=False)

    op.create_table(
        "parent_alerts",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("child_id", sa.Uuid(as_uuid=True), sa.ForeignKey("children.id", ondelete="SET NULL"), nullable=True),
        sa.Column("device_id", sa.Uuid(as_uuid=True), sa.ForeignKey("devices.id", ondelete="SET NULL"), nullable=True),
        sa.Column("alert_type", sa.String(length=32), nullable=False),
        sa.Column("severity", sa.String(length=16), nullable=False, server_default="warning"),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("is_read", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_parent_alerts_user_id", "parent_alerts", ["user_id"], unique=False)
    op.create_index("ix_parent_alerts_is_read", "parent_alerts", ["is_read"], unique=False)

    op.create_table(
        "ota_releases",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("uploaded_by", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("version", sa.String(length=32), nullable=False),
        sa.Column("board_profile", sa.String(length=48), nullable=False, server_default="esp32s3-n16r8"),
        sa.Column("chip_model", sa.String(length=32), nullable=False, server_default="esp32s3"),
        sa.Column("release_type", sa.String(length=16), nullable=False, server_default="app"),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("file_path", sa.String(length=512), nullable=False),
        sa.Column("file_size_bytes", sa.Integer(), nullable=False),
        sa.Column("checksum_sha256", sa.String(length=64), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("release_notes", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("version", "board_profile", "release_type", name="uq_ota_version_board_type"),
    )
    op.create_index("ix_ota_releases_filename", "ota_releases", ["filename"], unique=True)
    op.create_index("ix_ota_releases_board_active", "ota_releases", ["board_profile", "is_active"], unique=False)


def downgrade() -> None:
    op.drop_table("ota_releases")
    op.drop_table("parent_alerts")
    op.drop_table("learning_progress")
    op.drop_table("messages")
    op.drop_table("conversations")
    op.drop_table("provider_configs")
    op.drop_table("devices")
    op.drop_table("children")
    op.drop_table("refresh_tokens")
    op.drop_table("users")
