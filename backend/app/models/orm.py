from __future__ import annotations

import enum
import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class UserRole(str, enum.Enum):
    PARENT = "PARENT"
    ADMIN = "ADMIN"


class AgeGroup(str, enum.Enum):
    AGE_2_3 = "2-3"
    AGE_4_5 = "4-5"
    AGE_6_7 = "6-7"

    @classmethod
    def from_age(cls, age: int) -> str:
        if age <= 3:
            return cls.AGE_2_3.value
        if age <= 5:
            return cls.AGE_4_5.value
        return cls.AGE_6_7.value


class EducationMode(str, enum.Enum):
    STORYTELLER = "storyteller"
    WORDPLAY = "wordplay"
    CURIOSITY = "curiosity"
    MINIQUIZ = "miniquiz"
    GOODHABITS = "goodhabits"


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False, default=UserRole.PARENT.value)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    telegram_chat_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    telegram_alerts_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    refresh_tokens: Mapped[list[RefreshToken]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    children: Mapped[list[Child]] = relationship(back_populates="user", cascade="all, delete-orphan")
    devices: Mapped[list[Device]] = relationship(back_populates="user")
    provider_config: Mapped[ProviderConfig | None] = relationship(
        back_populates="user", uselist=False, cascade="all, delete-orphan"
    )
    nfc_cards: Mapped[list[NfcCard]] = relationship(back_populates="user", cascade="all, delete-orphan")


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    user: Mapped[User] = relationship(back_populates="refresh_tokens")


class Child(Base):
    __tablename__ = "children"
    __table_args__ = (
        CheckConstraint("age >= 2 AND age <= 7", name="ck_children_age_range"),
        CheckConstraint("daily_limit_minutes >= 5 AND daily_limit_minutes <= 120", name="ck_children_daily_limit"),
        Index("ix_children_user_id", "user_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    age: Mapped[int] = mapped_column(Integer, nullable=False)
    age_group: Mapped[str] = mapped_column(String(10), nullable=False)
    avatar_color: Mapped[str] = mapped_column(String(20), nullable=False, default="#6366F1")
    interests: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    default_mode: Mapped[str] = mapped_column(String(32), nullable=False, default=EducationMode.STORYTELLER.value)
    daily_limit_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    quiet_hours: Mapped[dict] = mapped_column(
        JSON,
        nullable=False,
        default=lambda: {"enabled": True, "start": "21:00", "end": "07:00", "timezone": "Asia/Ho_Chi_Minh"},
    )
    blocked_keywords: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    user: Mapped[User] = relationship(back_populates="children")
    devices: Mapped[list[Device]] = relationship(back_populates="child")
    conversations: Mapped[list[Conversation]] = relationship(
        back_populates="child", cascade="all, delete-orphan"
    )
    learning_progress: Mapped[list[LearningProgress]] = relationship(
        back_populates="child", cascade="all, delete-orphan"
    )


class Device(Base):
    __tablename__ = "devices"
    __table_args__ = (
        CheckConstraint("volume_percent >= 0 AND volume_percent <= 75", name="ck_devices_volume_cap"),
        Index("ix_devices_user_id", "user_id"),
        Index("ix_devices_activation_code", "activation_code"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # Nullable ONLY prior to parent 6-digit activation; all parent APIs filter strictly by user_id
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=True
    )
    child_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("children.id", ondelete="SET NULL"), nullable=True
    )
    mac_address: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False, default="EduBot")
    chip_model: Mapped[str] = mapped_column(String(32), nullable=False, default="esp32s3")
    board_profile: Mapped[str] = mapped_column(String(48), nullable=False, default="esp32s3-n16r8")
    firmware_version: Mapped[str] = mapped_column(String(32), nullable=False, default="1.0.0")
    activation_code: Mapped[str | None] = mapped_column(String(12), nullable=True)
    is_activated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_simulator: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    volume_percent: Mapped[int] = mapped_column(Integer, nullable=False, default=60)
    current_mode: Mapped[str] = mapped_column(String(32), nullable=False, default=EducationMode.STORYTELLER.value)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="offline")
    emotion: Mapped[str] = mapped_column(String(24), nullable=False, default="happy")
    battery_percent: Mapped[int] = mapped_column(Integer, nullable=False, default=100)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    user: Mapped[User | None] = relationship(back_populates="devices")
    child: Mapped[Child | None] = relationship(back_populates="devices")


class ProviderConfig(Base):
    __tablename__ = "provider_configs"
    __table_args__ = (
        UniqueConstraint("user_id", name="uq_provider_configs_user_id"),
        Index("ix_provider_configs_user_id", "user_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    asr_provider: Mapped[str] = mapped_column(String(48), nullable=False, default="gemini_direct_audio")
    llm_provider: Mapped[str] = mapped_column(String(48), nullable=False, default="gemini")
    llm_model: Mapped[str] = mapped_column(String(64), nullable=False, default="gemini-2.5-flash")
    tts_provider: Mapped[str] = mapped_column(String(48), nullable=False, default="edge_tts")
    tts_voice: Mapped[str] = mapped_column(String(64), nullable=False, default="vi-VN-HoaiMyNeural")
    speech_rate: Mapped[str] = mapped_column(String(16), nullable=False, default="-10%")
    # Fernet-encrypted JSON blob storing {gemini, deepgram, openai, elevenlabs}
    api_key_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    user: Mapped[User] = relationship(back_populates="provider_config")


class Conversation(Base):
    __tablename__ = "conversations"
    __table_args__ = (
        Index("ix_conversations_user_id", "user_id"),
        Index("ix_conversations_child_id", "child_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    child_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("children.id", ondelete="CASCADE"), nullable=False
    )
    device_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("devices.id", ondelete="SET NULL"), nullable=True
    )
    mode: Mapped[str] = mapped_column(String(32), nullable=False, default=EducationMode.STORYTELLER.value)
    duration_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    child: Mapped[Child] = relationship(back_populates="conversations")
    messages: Mapped[list[Message]] = relationship(
        back_populates="conversation", cascade="all, delete-orphan", order_by="Message.created_at"
    )


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (
        Index("ix_messages_user_id", "user_id"),
        Index("ix_messages_conversation_id", "conversation_id"),
        Index("ix_messages_safety_flag", "safety_flag"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False
    )
    role: Mapped[str] = mapped_column(String(24), nullable=False)  # child | assistant | parent_broadcast
    content_masked: Mapped[str] = mapped_column(Text, nullable=False)
    safety_flag: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    safety_reason: Mapped[str | None] = mapped_column(String(120), nullable=True)
    mood_tag: Mapped[str | None] = mapped_column(String(24), nullable=True)
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    conversation: Mapped[Conversation] = relationship(back_populates="messages")


class LearningProgress(Base):
    __tablename__ = "learning_progress"
    __table_args__ = (
        UniqueConstraint("child_id", "mode", name="uq_learning_progress_child_mode"),
        Index("ix_learning_progress_user_id", "user_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    child_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("children.id", ondelete="CASCADE"), nullable=False
    )
    mode: Mapped[str] = mapped_column(String(32), nullable=False)
    stars_earned: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    vocabulary_words: Mapped[list[dict]] = mapped_column(JSON, nullable=False, default=list)
    sessions_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    child: Mapped[Child] = relationship(back_populates="learning_progress")


class ParentAlert(Base):
    __tablename__ = "parent_alerts"
    __table_args__ = (
        Index("ix_parent_alerts_user_id", "user_id"),
        Index("ix_parent_alerts_is_read", "is_read"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    child_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("children.id", ondelete="SET NULL"), nullable=True
    )
    device_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("devices.id", ondelete="SET NULL"), nullable=True
    )
    alert_type: Mapped[str] = mapped_column(String(32), nullable=False)  # safety_flag | quota_reached | negative_mood
    severity: Mapped[str] = mapped_column(String(16), nullable=False, default="warning")  # info | warning | critical
    message: Mapped[str] = mapped_column(Text, nullable=False)
    is_read: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class OTARelease(Base):
    __tablename__ = "ota_releases"
    __table_args__ = (
        UniqueConstraint("version", "board_profile", "release_type", name="uq_ota_version_board_type"),
        Index("ix_ota_releases_board_active", "board_profile", "is_active"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    uploaded_by: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    version: Mapped[str] = mapped_column(String(32), nullable=False)
    board_profile: Mapped[str] = mapped_column(String(48), nullable=False, default="esp32s3-n16r8")
    chip_model: Mapped[str] = mapped_column(String(32), nullable=False, default="esp32s3")
    release_type: Mapped[str] = mapped_column(String(16), nullable=False, default="app")  # app | merged
    filename: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    file_path: Mapped[str] = mapped_column(String(512), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    checksum_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    release_notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class NfcCard(Base):
    __tablename__ = "nfc_cards"
    __table_args__ = (
        UniqueConstraint("user_id", "uid", name="uq_nfc_cards_user_uid"),
        CheckConstraint("category IN ('ANIMAL', 'LETTER', 'STORY', 'HABIT')", name="ck_nfc_cards_category"),
        Index("ix_nfc_cards_user_id", "user_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    uid: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    category: Mapped[str] = mapped_column(String(24), nullable=False, default="ANIMAL")
    prompt_hint: Mapped[str] = mapped_column(Text, nullable=False, default="")
    sfx_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    user: Mapped[User] = relationship(back_populates="nfc_cards")
