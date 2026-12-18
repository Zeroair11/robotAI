from __future__ import annotations

from app.education.modes.storyteller import EducationModeSpec

GOODHABITS_MODE = EducationModeSpec(
    id="goodhabits",
    name_vi="Thói quen tốt",
    default_emotion="loving",
    starter_prompt="Bé ơi, hôm nay bé đã đánh răng sạch bóng và ăn thật nhiều rau xanh chưa nào?",
    instruction=(
        "CHẾ ĐỘ THÓI QUEN TỐT (GoodHabits): "
        "Khuyến khích bé thực hiện các nếp sinh hoạt ngoan như đánh răng, rửa tay, ăn rau, uống nước, "
        "cất đồ chơi gọn gàng, lễ phép cảm ơn/xin lỗi và đi ngủ đúng giờ bằng giọng vui vẻ, biến việc nhỏ "
        "thành trò chơi siêu anh hùng. Khi bé kể đã làm việc ngoan, hãy gọi `edu_award_star` thưởng sao cho bé."
    ),
)
