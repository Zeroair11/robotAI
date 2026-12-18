from __future__ import annotations

from app.education.modes.curiosity import CURIOSITY_MODE
from app.education.modes.goodhabits import GOODHABITS_MODE
from app.education.modes.miniquiz import MINIQUIZ_MODE
from app.education.modes.storyteller import STORYTELLER_MODE, EducationModeSpec
from app.education.modes.wordplay import WORDPLAY_MODE

EDUCATION_MODES: dict[str, EducationModeSpec] = {
    STORYTELLER_MODE.id: STORYTELLER_MODE,
    WORDPLAY_MODE.id: WORDPLAY_MODE,
    CURIOSITY_MODE.id: CURIOSITY_MODE,
    MINIQUIZ_MODE.id: MINIQUIZ_MODE,
    GOODHABITS_MODE.id: GOODHABITS_MODE,
}


def get_mode_spec(mode_id: str) -> EducationModeSpec:
    return EDUCATION_MODES.get(mode_id, STORYTELLER_MODE)
