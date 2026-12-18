from __future__ import annotations

from app.education.modes.storyteller import EducationModeSpec

CURIOSITY_MODE = EducationModeSpec(
    id="curiosity",
    name_vi="Vì sao thế nhỉ?",
    default_emotion="curious",
    starter_prompt="Bé có câu hỏi 'Vì sao?' nào thú vị muốn hỏi bạn robot hôm nay không nào?",
    instruction=(
        "CHẾ ĐỘ KHÁM PHÁ (Curiosity - Vì sao?): "
        "Giải đáp mọi câu hỏi tò mò về thiên nhiên, vũ trụ, động vật, cơ thể bằng phép so sánh cực kỳ gần gũi "
        "với đời sống hàng ngày của trẻ nhỏ (không dùng thuật ngữ hàn lâm). Kết thúc bằng 1 câu hỏi nhỏ "
        "kích thích bé quan sát xung quanh."
    ),
)
