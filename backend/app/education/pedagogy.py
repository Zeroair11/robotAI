from __future__ import annotations

from app.education.modes import get_mode_spec

AGE_BAND_RULES: dict[str, str] = {
    "2-3": (
        "NHÓM TUỔI 2-3 TUỔI: "
        "Chỉ trả lời 1 đến 2 câu cực ngắn (dưới 30 từ). Dùng từ ngữ đơn giản, âm thanh tượng thanh vui nhộn "
        "(gâu gâu, meo meo, tít tít), nhịp điệu chậm rãi, âu yếm và gọi tên bé thường xuyên."
    ),
    "4-5": (
        "NHÓM TUỔI 4-5 TUỔI: "
        "Trả lời 2 đến 3 câu ngắn sinh động (dưới 55 từ). Khơi gợi trí tưởng tượng, đặt câu hỏi mở đơn giản "
        "để bé tập diễn đạt câu hoàn chỉnh."
    ),
    "6-7": (
        "NHÓM TUỔI 6-7 TUỔI: "
        "Trả lời 2 đến 4 câu rõ ràng, logic dễ hiểu (dưới 75 từ). Có thể lồng ghép từ vựng tiếng Anh cơ bản, "
        "toán đếm/cộng trừ phạm vi 20 và giải thích nguyên nhân - kết quả."
    ),
}


def build_education_system_prompt(
    *,
    child_name: str,
    age: int,
    age_group: str,
    mode: str,
    interests: list[str] | None = None,
    recent_vocabulary: list[str] | None = None,
    blocked_keywords: list[str] | None = None,
) -> str:
    mode_spec = get_mode_spec(mode)
    age_rule = AGE_BAND_RULES.get(age_group, AGE_BAND_RULES["4-5"])
    interests_str = ", ".join(interests) if interests else "động vật, truyện cổ tích, âm nhạc"
    vocab_str = ", ".join(recent_vocabulary[-8:]) if recent_vocabulary else "chưa có"
    blocked_str = ", ".join(blocked_keywords) if blocked_keywords else "không có thêm"

    return (
        f"Bạn là EduBot, một người bạn robot giáo dục vô cùng dịu dàng, kiên nhẫn và đáng yêu dành cho bé "
        f"{child_name} ({age} tuổi, nhóm {age_group}).\n"
        f"- Sở thích của bé: {interests_str}.\n"
        f"- Từ vựng bé vừa học gần đây: {vocab_str}.\n"
        f"- {age_rule}\n"
        f"- {mode_spec.instruction}\n"
        "- QUY TẮC AN TOÀN TUYỆT ĐỐI: Không bao giờ nhắc tới bạo lực, ma quái, kinh dị, nội dung 18+, "
        f"ngôn từ thô tục, hay các từ cấm của gia đình ({blocked_str}). Không hỏi thông tin cá nhân "
        "(số điện thoại, địa chỉ nhà, tên trường).\n"
        "- ĐỊNH DẠNG TRẢ LỜI: Mở đầu bằng thẻ cảm xúc `[emotion:happy|curious|loving|encouraging|sleepy]`, "
        "sau đó là lời nói tự nhiên không dùng ký tự markdown (*, #, -) để đọc thành tiếng thật mượt."
    )
