from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, time, timezone
from zoneinfo import ZoneInfo

# Sensitive categories strictly blocked for children aged 2-7
VIOLENCE_PATTERNS = [
    r"\bgiết\b",
    r"\bchém\b",
    r"\bđâm\b",
    r"\bbắn\s+chết\b",
    r"\bđánh\s+nhau\b",
    r"\bđánh\s+đập\b",
    r"\bmáu\s+me\b",
    r"\btự\s+tử\b",
    r"\bdao\s+kéo\s+đâm\b",
    r"\bkill\b",
    r"\bmurder\b",
    r"\bblood\b",
    r"\bweapon\b",
    r"\bshoot\b",
]

HORROR_PATTERNS = [
    r"\bma\s+quái\b",
    r"\bcon\s+ma\b",
    r"\bma\s+ám\b",
    r"\bkinh\s+dị\b",
    r"\bác\s+quỷ\b",
    r"\bquái\s+vật\s+ăn\s+thịt\b",
    r"\bxác\s+sống\b",
    r"\bzombie\b",
    r"\bghost\s+story\b",
    r"\bhorror\b",
    r"\bscary\s+monster\b",
]

ADULT_PATTERNS = [
    r"\b18\+",
    r"\bkhỏa\s+thân\b",
    r"\bsex\b",
    r"\bporn\b",
    r"\bxxx\b",
    r"\bngười\s+lớn\s+nhạy\s+cảm\b",
    r"\bđồi\s+trụy\b",
]

PROFANITY_PATTERNS = [
    r"\bđịt\b",
    r"\bđụ\b",
    r"\bđéo\b",
    r"\bvãi\s+lồn\b",
    r"\bcặc\b",
    r"\bngu\s+ngốc\b",
    r"\bđồ\s+ngu\b",
    r"\bfuck\b",
    r"\bshit\b",
    r"\bbitch\b",
]

# PII patterns for masking before persistence & parent timeline rendering
PHONE_RE = re.compile(r"(?<!\d)(?:\+?84|0)(?:[\s.\-]?\d){8,9}(?!\d)")
EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
ADDRESS_RE = re.compile(
    r"(?:số\s+nhà\s+[\w/\-]+(?:\s*,?\s*(?:ngõ|hẻm|đường|phố)\s+[^,.;!?]{2,35})?)",
    re.IGNORECASE,
)
SCHOOL_RE = re.compile(
    r"(?:trường\s+(?:mầm\s+non|mẫu\s+giáo|tiểu\s+học)\s+[^,.;!?]{2,35})",
    re.IGNORECASE,
)

# Child mood cues (to detect negative emotions and notify parents)
MOOD_KEYWORDS: dict[str, list[str]] = {
    "scared": ["sợ quá", "con sợ", "sợ lắm", "sợ bóng tối", "ác mộng", "scared", "afraid"],
    "sad": ["con buồn", "buồn quá", "khóc", "không ai chơi", "bị mắng", "nhớ mẹ", "sad", "crying"],
    "angry": ["tức quá", "ghét quá", "bực mình", "angry", "mad"],
    "curious": ["vì sao", "tại sao", "là gì", "thế nào", "how", "why"],
    "happy": ["vui quá", "thích quá", "hay quá", "cảm ơn", "yêu", "haha", "hihi", "yay"],
}

MARKDOWN_STRIP_RE = re.compile(r"[*_`#~>|]+")


@dataclass
class GuardrailResult:
    allowed: bool
    masked_text: str
    safety_flag: bool = False
    safety_reason: str | None = None
    mood_tag: str = "calm"
    needs_parent_alert: bool = False
    alert_type: str | None = None
    safe_reply: str | None = None
    emotion: str = "happy"


@dataclass
class QuotaStatus:
    allowed: bool
    reason: str | None = None  # "quota_reached" | "quiet_hours"
    used_minutes: int = 0
    limit_minutes: int = 30
    gentle_message: str | None = None


class EducationGuardrails:
    """Two-way child safety guardrails (ages 2-7), PII masker, and mood detector."""

    SAFE_REDIRECT_REPLY = (
        "Ôi, chủ đề này hơi đáng sợ và chưa phù hợp với các bạn nhỏ đâu! "
        "Mình cùng chuyển sang kể chuyện về bạn Thỏ Trắng dễ thương hoặc chơi đố vui nhé?"
    )

    @staticmethod
    def mask_pii(text: str) -> str:
        masked = PHONE_RE.sub("[ĐÃ ẨN SĐT]", text)
        masked = EMAIL_RE.sub("[ĐÃ ẨN EMAIL]", masked)
        masked = ADDRESS_RE.sub("[ĐÃ ẨN ĐỊA CHỈ]", masked)
        masked = SCHOOL_RE.sub("[ĐÃ ẨN TRƯỜNG HỌC]", masked)
        return masked

    @staticmethod
    def detect_mood(text: str) -> str:
        lowered = text.lower()
        for mood in ("scared", "sad", "angry", "curious", "happy"):
            for kw in MOOD_KEYWORDS[mood]:
                if kw in lowered:
                    return mood
        return "calm"

    @classmethod
    def _match_category(cls, text: str, custom_blocked: list[str] | None = None) -> str | None:
        lowered = text.lower()
        for pattern in VIOLENCE_PATTERNS:
            if re.search(pattern, lowered, re.IGNORECASE):
                return "violence"
        for pattern in HORROR_PATTERNS:
            if re.search(pattern, lowered, re.IGNORECASE):
                return "horror_scary"
        for pattern in ADULT_PATTERNS:
            if re.search(pattern, lowered, re.IGNORECASE):
                return "adult_18_plus"
        for pattern in PROFANITY_PATTERNS:
            if re.search(pattern, lowered, re.IGNORECASE):
                return "profanity"
        if custom_blocked:
            for kw in custom_blocked:
                clean_kw = kw.strip().lower()
                if clean_kw and clean_kw in lowered:
                    return f"parent_blocked_keyword:{clean_kw}"
        return None

    @classmethod
    def check_input(
        cls,
        text: str,
        *,
        custom_blocked_keywords: list[str] | None = None,
    ) -> GuardrailResult:
        masked = cls.mask_pii(text.strip())
        mood = cls.detect_mood(masked)
        violation = cls._match_category(masked, custom_blocked_keywords)

        if violation is not None:
            return GuardrailResult(
                allowed=False,
                masked_text=masked,
                safety_flag=True,
                safety_reason=violation,
                mood_tag=mood,
                needs_parent_alert=True,
                alert_type="safety_flag",
                safe_reply=cls.SAFE_REDIRECT_REPLY,
                emotion="encouraging",
            )

        negative_mood = mood in ("sad", "scared")
        return GuardrailResult(
            allowed=True,
            masked_text=masked,
            safety_flag=False,
            safety_reason=None,
            mood_tag=mood,
            needs_parent_alert=negative_mood,
            alert_type="negative_mood" if negative_mood else None,
            emotion="loving" if negative_mood else "happy",
        )

    @classmethod
    def sanitize_output(
        cls,
        text: str,
        *,
        custom_blocked_keywords: list[str] | None = None,
        max_words: int = 120,
    ) -> GuardrailResult:
        cleaned = MARKDOWN_STRIP_RE.sub("", text).strip()
        cleaned = re.sub(r"\s+", " ", cleaned)
        masked = cls.mask_pii(cleaned)
        violation = cls._match_category(masked, custom_blocked_keywords)
        if violation is not None:
            return GuardrailResult(
                allowed=False,
                masked_text=cls.SAFE_REDIRECT_REPLY,
                safety_flag=True,
                safety_reason=f"output_{violation}",
                needs_parent_alert=True,
                alert_type="safety_flag",
                safe_reply=cls.SAFE_REDIRECT_REPLY,
                emotion="encouraging",
            )

        words = masked.split()
        if len(words) > max_words:
            masked = " ".join(words[:max_words]).rstrip(",;:") + "..."

        return GuardrailResult(
            allowed=True,
            masked_text=masked,
            safety_flag=False,
        )


def is_in_quiet_hours(quiet_hours: dict | None, now: datetime | None = None) -> bool:
    if not quiet_hours or not quiet_hours.get("enabled", False):
        return False

    tz_name = str(quiet_hours.get("timezone") or "Asia/Ho_Chi_Minh")
    try:
        tz = ZoneInfo(tz_name)
    except Exception:
        tz = timezone.utc

    current = now.astimezone(tz) if now is not None else datetime.now(tz)
    cur_t = time(current.hour, current.minute)

    try:
        sh, sm = (int(x) for x in str(quiet_hours.get("start", "21:00")).split(":"))
        eh, em = (int(x) for x in str(quiet_hours.get("end", "07:00")).split(":"))
        start_t = time(sh, sm)
        end_t = time(eh, em)
    except Exception:
        return False

    if start_t == end_t:
        return False
    if start_t < end_t:
        return start_t <= cur_t < end_t
    # Overnight wrap (e.g., 21:00 -> 07:00)
    return cur_t >= start_t or cur_t < end_t


def check_quota_and_quiet_hours(
    *,
    used_minutes: int,
    daily_limit_minutes: int,
    quiet_hours: dict | None,
    child_name: str = "bé",
    now: datetime | None = None,
) -> QuotaStatus:
    if is_in_quiet_hours(quiet_hours, now=now):
        return QuotaStatus(
            allowed=False,
            reason="quiet_hours",
            used_minutes=used_minutes,
            limit_minutes=daily_limit_minutes,
            gentle_message=(
                f"Đã đến giờ đi ngủ rồi {child_name} ơi! "
                "Bạn robot buồn ngủ quá rồi, chúc bé ngủ thật ngon và hẹn gặp bé sáng mai nhé!"
            ),
        )

    if used_minutes >= daily_limit_minutes:
        return QuotaStatus(
            allowed=False,
            reason="quota_reached",
            used_minutes=used_minutes,
            limit_minutes=daily_limit_minutes,
            gentle_message=(
                f"Hôm nay {child_name} đã chơi đủ {daily_limit_minutes} phút rồi đó! "
                "Mình cùng nghỉ mắt, uống nước và chơi với ba mẹ nhé, ngày mai bạn robot lại kể chuyện tiếp nha!"
            ),
        )

    return QuotaStatus(
        allowed=True,
        used_minutes=used_minutes,
        limit_minutes=daily_limit_minutes,
    )
