import os
import random
from dataclasses import dataclass
from telegram import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Update,
)
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "YOUR_BOT_TOKEN_HERE")
CARDS_DIR = "cards"

TOPICS = {
    "love": "Tình yêu",
    "career": "Sự nghiệp",
    "finance": "Tài chính",
    "general": "Tổng quan",
}


@dataclass(frozen=True)
class TarotCard:
    card_id: str
    name: str
    image: str
    meaning_general: str
    meaning_love: str
    meaning_career: str
    meaning_finance: str


# Mẫu bộ bài (bạn mở rộng đủ 76 lá + ảnh tương ứng trong thư mục cards/)
DECK: list[TarotCard] = [
    TarotCard(
        card_id="fool",
        name="The Fool (0)",
        image="00_the_fool.jpg",
        meaning_general="Khởi đầu mới, dám bước ra khỏi vùng an toàn nhưng cần giữ sự tỉnh táo.",
        meaning_love="Mở lòng cho mối quan hệ mới hoặc làm mới cảm xúc, tránh vội vàng phán xét.",
        meaning_career="Cơ hội thử sức ở vai trò/dự án lạ; hãy học nhanh và ghi chép rõ ràng.",
        meaning_finance="Cẩn trọng chi tiêu bốc đồng; nên thử nghiệm với ngân sách nhỏ.",
    ),
    TarotCard(
        card_id="magician",
        name="The Magician (I)",
        image="01_the_magician.jpg",
        meaning_general="Bạn đã có đủ công cụ và kỹ năng; trọng tâm là hành động có chủ đích.",
        meaning_love="Chủ động giao tiếp, sự thu hút rõ ràng và chân thành sẽ tạo bước ngoặt.",
        meaning_career="Thời điểm tốt để đàm phán, thuyết trình hoặc ra mắt ý tưởng cá nhân.",
        meaning_finance="Tận dụng kỹ năng phụ/nguồn lực sẵn có để tăng thu nhập.",
    ),
    TarotCard(
        card_id="high_priestess",
        name="The High Priestess (II)",
        image="02_the_high_priestess.jpg",
        meaning_general="Trực giác mạnh, chưa nên công bố hết kế hoạch khi chưa đủ dữ kiện.",
        meaning_love="Cảm xúc ngầm nhiều hơn lời nói; quan sát hành động trước khi quyết định.",
        meaning_career="Nên nghiên cứu sâu, kiểm tra kỹ hợp đồng/con số trước khi ký.",
        meaning_finance="Giữ tiền mặt, tránh đầu tư theo tin đồn.",
    ),
]


def build_topic_keyboard() -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton("❤️ Tình yêu", callback_data="topic:love"),
            InlineKeyboardButton("💼 Sự nghiệp", callback_data="topic:career"),
        ],
        [
            InlineKeyboardButton("💰 Tài chính", callback_data="topic:finance"),
            InlineKeyboardButton("✨ Tổng quan", callback_data="topic:general"),
        ],
    ]
    return InlineKeyboardMarkup(rows)


def build_pick_keyboard(drawn_cards: list[TarotCard]) -> InlineKeyboardMarkup:
    buttons = [
        InlineKeyboardButton(f"Lá {idx + 1}", callback_data=f"pick:{idx}")
        for idx in range(len(drawn_cards))
    ]
    return InlineKeyboardMarkup([buttons])


def get_card_meaning(card: TarotCard, topic_key: str) -> str:
    mapping = {
        "love": card.meaning_love,
        "career": card.meaning_career,
        "finance": card.meaning_finance,
        "general": card.meaning_general,
    }
    return mapping.get(topic_key, card.meaning_general)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    context.user_data.clear()
    context.user_data["step"] = "choose_topic"
    await update.message.reply_text(
        "Chào bạn, hôm nay bạn muốn xem Tarot về chủ đề nào?",
        reply_markup=build_topic_keyboard(),
    )


async def handle_topic_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()

    topic_key = query.data.split(":", 1)[1]
    topic_label = TOPICS.get(topic_key, "Tổng quan")

    context.user_data["topic_key"] = topic_key
    context.user_data["topic_label"] = topic_label
    context.user_data["step"] = "wait_question"

    await query.edit_message_text(
        f"Bạn đã chọn chủ đề: **{topic_label}**.\n"
        "Hãy gửi câu hỏi cụ thể bạn đang băn khoăn (hoặc gõ `bỏ qua` để rút bài ngay).",
        parse_mode="Markdown",
    )


async def handle_question_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if context.user_data.get("step") != "wait_question":
        await update.message.reply_text("Gõ /start để bắt đầu một lượt xem Tarot mới nhé.")
        return

    text = (update.message.text or "").strip()
    question = "" if text.lower() in {"bỏ qua", "bo qua", "skip"} else text
    context.user_data["question"] = question

    # Rút ngẫu nhiên 3 lá không trùng trong bộ bài
    sample_size = min(3, len(DECK))
    drawn = random.sample(DECK, sample_size)
    context.user_data["drawn_ids"] = [c.card_id for c in drawn]
    context.user_data["step"] = "pick_card"

    q_display = question if question else "(Không đặt câu hỏi riêng)"
    await update.message.reply_text(
        f"Chủ đề: {context.user_data['topic_label']}\n"
        f"Câu hỏi: {q_display}\n\n"
        "Mình đã trải 3 lá bài úp. Hãy chọn **1 trong 3 lá** bên dưới:",
        parse_mode="Markdown",
        reply_markup=build_pick_keyboard(drawn),
    )


async def handle_pick_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()

    if context.user_data.get("step") != "pick_card":
        await query.edit_message_text("Phiên này đã kết thúc. Gõ /start để rút lượt mới.")
        return

    idx = int(query.data.split(":", 1)[1])
    drawn_ids = context.user_data.get("drawn_ids", [])
    if idx < 0 or idx >= len(drawn_ids):
        return

    card_map = {c.card_id: c for c in DECK}
    chosen_card = card_map[drawn_ids[idx]]

    topic_key = context.user_data.get("topic_key", "general")
    topic_label = context.user_data.get("topic_label", "Tổng quan")
    question = context.user_data.get("question", "")
    meaning = get_card_meaning(chosen_card, topic_key)

    image_path = os.path.join(CARDS_DIR, chosen_card.image)
    caption = f"Lá bạn chọn: **{chosen_card.name}** ({topic_label})"

    await query.edit_message_text(f"Bạn đã chọn **Lá {idx + 1}**.", parse_mode="Markdown")

    # 1. Gửi hình ảnh lá bài
    if os.path.exists(image_path):
        with open(image_path, "rb") as img:
            await query.message.reply_photo(photo=img, caption=caption, parse_mode="Markdown")
    else:
        await query.message.reply_text(f"{caption}\n(Thiếu file ảnh: {image_path})", parse_mode="Markdown")

    # 2. Gửi tin nhắn tiếp theo liên quan đến thông điệp và câu hỏi
    q_line = f"Câu hỏi của bạn: *{question}*\n\n" if question else ""
    message_text = (
        f"🔮 **Thông điệp dành cho bạn**\n"
        f"{q_line}"
        f"{meaning}\n\n"
        f"Gợi ý bước tiếp theo: hãy đối chiếu lá **{chosen_card.name}** với tình huống thực tế trong 7 ngày tới. "
        f"Muốn xem tiếp, gõ /start."
    )
    await query.message.reply_text(message_text, parse_mode="Markdown")

    context.user_data["step"] = "done"


def main() -> None:
    if len(DECK) != 76:
        print(f"Cảnh báo: DECK hiện có {len(DECK)} lá (bạn yêu cầu 76 lá).")

    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CallbackQueryHandler(handle_topic_callback, pattern=r"^topic:"))
    app.add_handler(CallbackQueryHandler(handle_pick_callback, pattern=r"^pick:"))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_question_message))

    print("Bot Tarot đang chạy...")
    app.run_polling()


if __name__ == "__main__":
    main()
