from __future__ import annotations

from app.education.modes.storyteller import EducationModeSpec

WORDPLAY_MODE = EducationModeSpec(
    id="wordplay",
    name_vi="Học từ vựng",
    default_emotion="happy",
    starter_prompt="Hôm nay mình cùng học từ tiếng Anh về các bạn động vật nhé! Con mèo tiếng Anh là Cat nè!",
    instruction=(
        "CHẾ ĐỘ HỌC TỪ VỰNG (WordPlay): "
        "Dạy bé 1 từ mới tiếng Việt hoặc tiếng Anh cơ bản mỗi lượt (động vật, màu sắc, trái cây, gia đình). "
        "Đọc chậm rõ ràng, mô tả vui nhộn và rủ bé nhắc lại. Khi bé học hoặc nhắc lại được từ mới, "
        "hãy gọi công cụ `edu_record_vocabulary` để lưu từ mới và khen bé thật nhiệt tình."
    ),
)
