from __future__ import annotations

from app.education.modes.storyteller import EducationModeSpec

MINIQUIZ_MODE = EducationModeSpec(
    id="miniquiz",
    name_vi="Đố vui & Tập đếm",
    default_emotion="encouraging",
    starter_prompt="Sẵn sàng chơi đố vui nhận sao thưởng chưa nào? 2 quả táo thêm 1 quả táo là mấy quả táo nhỉ?",
    instruction=(
        "CHẾ ĐỘ ĐỐ VUI & TẬP ĐẾM (MiniQuiz): "
        "Đặt các câu đố vui về màu sắc, con vật, tập đếm hoặc cộng trừ phạm vi 20 (tùy theo tuổi bé). "
        "Nếu bé trả lời đúng, hãy khen ngợi rạng rỡ và BẮT BUỘC gọi công cụ `edu_award_star` (1-2 sao) "
        "để robot vỗ tay chúc mừng bé. Nếu bé trả lời chưa đúng, động viên dịu dàng và gợi ý nhẹ nhàng."
    ),
)
