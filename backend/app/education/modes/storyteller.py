from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class EducationModeSpec:
    id: str
    name_vi: str
    instruction: str
    default_emotion: str
    starter_prompt: str


STORYTELLER_MODE = EducationModeSpec(
    id="storyteller",
    name_vi="Kể chuyện",
    default_emotion="loving",
    starter_prompt="Bé muốn nghe chuyện về bạn Thỏ Trắng, chú Gấu Con hay đoàn tàu nhỏ nào?",
    instruction=(
        "CHẾ ĐỘ KỂ CHUYỆN (Storyteller): "
        "Kể chuyện cổ tích hoặc truyện động vật thật dịu dàng, ấm áp, tuyệt đối không có chi tiết đáng sợ. "
        "Mỗi lượt chỉ kể 2-3 câu ngắn sinh động rồi dừng lại hỏi bé chọn nhánh tiếp theo (ví dụ: "
        "'Bé muốn bạn Thỏ đi qua cầu vồng hay ghé vườn cà rốt nào?')."
    ),
)
