import asyncio
import json
import os
import random
import re
import threading
import unicodedata
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import discord
from discord.ext import commands

try:
    from google import genai
except ImportError:  # pragma: no cover
    genai = None

DECK_PATH = "deck.json"
CARDS_DIR = "cards"
DISCORD_TOKEN = os.getenv("DISCORD_TOKEN", "").strip()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
PORT = int(os.getenv("PORT", "10000"))

TOPICS = {
    "love": "Tình yêu",
    "career": "Sự nghiệp",
    "finance": "Tài chính",
    "general": "Tổng quan",
}


@dataclass(frozen=True)
class TarotCard:
    index: int
    name: str
    vi_name: str
    upright: str
    reversed: str
    image: str | None


def slugify_name(name: str) -> str:
    normalized = unicodedata.normalize("NFKD", name)
    ascii_only = normalized.encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"[^a-z0-9]+", "_", ascii_only).strip("_")


def find_existing_file_case_insensitive(directory: str, target_filename: str) -> str | None:
    if not os.path.isdir(directory):
        return None
    target_lower = target_filename.lower()
    try:
        for entry in os.listdir(directory):
            if entry.lower() == target_lower:
                full_path = os.path.join(directory, entry)
                if os.path.isfile(full_path):
                    return full_path
    except OSError:
        return None
    return None


def resolve_card_image(card_data: dict[str, Any], index: int, name: str) -> str | None:
    explicit = card_data.get("image")
    if isinstance(explicit, str) and explicit.strip():
        candidate = explicit.strip()
        if os.path.isfile(candidate):
            return candidate
        found = find_existing_file_case_insensitive(CARDS_DIR, os.path.basename(candidate))
        if found:
            return found

    slug = slugify_name(name)
    candidates = [
        f"{index:02d}_{slug}.jpg",
        f"{index:02d}_{slug}.png",
        f"{index:02d}_{slug}.webp",
        f"{slug}.jpg",
        f"{slug}.png",
    ]
    for filename in candidates:
        found = find_existing_file_case_insensitive(CARDS_DIR, filename)
        if found:
            return found
    return None


def load_deck(path: str = DECK_PATH) -> list[TarotCard]:
    with open(path, "r", encoding="utf-8") as f:
        raw = json.load(f)

    if isinstance(raw, dict) and isinstance(raw.get("cards"), list):
        items = raw["cards"]
    elif isinstance(raw, list):
        items = raw
    else:
        raise ValueError("deck.json phải là một list [...] hoặc object có khóa 'cards'.")

    deck: list[TarotCard] = []
    for idx, item in enumerate(items):
        name = str(item.get("name", f"Card {idx}")).strip()
        vi_name = str(item.get("vi") or name).strip()
        upright = str(item.get("upright", "")).strip()
        reversed_text = str(item.get("reversed", "")).strip()
        image_path = resolve_card_image(item, idx, name)
        deck.append(
            TarotCard(
                index=idx,
                name=name,
                vi_name=vi_name,
                upright=upright,
                reversed=reversed_text,
                image=image_path,
            )
        )
    return deck


DECK: list[TarotCard] = load_deck()
gemini_client = genai.Client(api_key=GEMINI_API_KEY) if (genai and GEMINI_API_KEY) else None

if genai is None:
    print("WARN: Chưa cài google-genai (genai is None).")
elif not GEMINI_API_KEY:
    print("WARN: Thiếu GEMINI_API_KEY.")
else:
    print("INFO: Đã khởi tạo gemini_client.")


def start_health_server() -> None:
    class HealthHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(b"OK")

        def log_message(self, format: str, *args: Any) -> None:
            return

    def _serve() -> None:
        server = ThreadingHTTPServer(("0.0.0.0", PORT), HealthHandler)
        print(f"Health server đang lắng nghe cổng {PORT}.")
        server.serve_forever()

    thread = threading.Thread(target=_serve, daemon=True)
    thread.start()


def _build_smart_fallback(
    card_title: str,
    orientation: str,
    base_meaning: str,
    topic_label: str,
    question: str,
    direct_question_mode: bool,
) -> str:
    q = question.strip()
    q_low = q.lower()
    meaning_clean = base_meaning.rstrip(". ")

    if not q:
        return (
            f"**Ý nghĩa ({orientation}):** {meaning_clean}.\n"
            f"Gợi ý áp dụng cho **{topic_label}**: đối chiếu lá **{card_title}** với tình huống "
            f"của bạn trong 7 ngày tới."
        )

    if any(
        k in q_low
        for k in (
            "có không",
            "có nên",
            "được không",
            "thành công không",
            "may mắn không",
            "đỗ không",
            "qua không",
        )
    ):
        if orientation == "Xuôi":
            verdict = "Xu hướng nghiêng về **Có / Khả thi**, nhưng cần giữ nhịp."
        else:
            verdict = "Xu hướng nghiêng về **Chưa nên vội / Cần cân nhắc thêm**."
        return (
            f"{verdict} Với câu hỏi *\"{q}\"*, lá **{card_title} ({orientation})** cho thấy: "
            f"{meaning_clean}. Nên kiểm tra lại điều kiện thực tế trước khi chốt."
        )

    if any(
        k in q_low
        for k in ("khi nào", "bao giờ", "ai sẽ", "đội nào", "bên nào", "chọn gì", "nên chọn")
    ):
        note = (
            "Tarot không chốt cứng tên người/đội hay mốc giờ cố định, nhưng "
            if direct_question_mode
            else ""
        )
        return (
            f"{note}qua lá **{card_title} ({orientation})**, trọng tâm nằm ở: {meaning_clean}. "
            f"Hãy ưu tiên yếu tố nào đang có tín hiệu rõ và ít rủi ro nhất ở thời điểm hiện tại."
        )

    return (
        f"Trả lời trực tiếp cho *\"{q}\"*: lá **{card_title} ({orientation})** phản ánh "
        f"{meaning_clean}. Hành động nên làm ngay là chốt 1 bước nhỏ phù hợp với bối cảnh hiện tại."
    )


async def generate_reading_text(
    card: TarotCard,
    is_reversed: bool,
    topic_label: str,
    question: str,
    direct_question_mode: bool = False,
) -> str:
    orientation = "Ngược" if is_reversed else "Xuôi"
    base_meaning = card.reversed if is_reversed else card.upright
    q_display = question.strip()
    card_title = f"{card.vi_name} ({card.name})" if card.vi_name != card.name else card.name

    if gemini_client is not None and q_display:
        prompt = (
            "Bạn là người giải Tarot thẳng thắn, thực tế, không lan man.\n"
            f"Chế độ: {'Trả lời trực tiếp câu hỏi' if direct_question_mode else f'Chủ đề {topic_label}'}\n"
            f"Câu hỏi: {q_display}\n"
            f"Lá bài: {card_title} ({orientation})\n"
            f"Ý nghĩa gốc: {base_meaning}\n\n"
            "Yêu cầu:\n"
            "1. Câu đầu tiên trả lời thẳng vào câu hỏi (Có / Chưa / Nên cân nhắc / Xu hướng chính).\n"
            "2. 2-3 câu tiếp theo giải thích vì sao lá bài này khớp với câu hỏi.\n"
            "3. Kết thúc bằng 1 hành động cụ thể."
        )
        try:
            resp = await gemini_client.aio.models.generate_content(
                model="gemini-2.5-flash",
                contents=prompt,
            )
            if getattr(resp, "text", None) and resp.text.strip():
                return resp.text.strip()
        except Exception as exc:
            print(f"Gemini fallback ({type(exc).__name__}): {exc}")

    return _build_smart_fallback(
        card_title=card_title,
        orientation=orientation,
        base_meaning=base_meaning,
        topic_label=topic_label,
        question=q_display,
        direct_question_mode=direct_question_mode,
    )


class QuestionModal(discord.ui.Modal, title="Đặt câu hỏi cho lượt Tarot"):
    question_input = discord.ui.TextInput(
        label="Câu hỏi của bạn (có thể để trống)",
        placeholder="Ví dụ: Mình có nên nhận lời đề nghị này không?",
        required=False,
        max_length=300,
    )

    def __init__(self, topic_key: str, owner_id: int) -> None:
        super().__init__()
        self.topic_key = topic_key
        self.owner_id = owner_id

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message("Lượt này không thuộc về bạn.", ephemeral=True)
            return

        if len(DECK) < 3:
            await interaction.response.send_message(
                "Bộ bài trong `deck.json` cần ít nhất 3 lá để trải bài.",
                ephemeral=True,
            )
            return

        question = self.question_input.value.strip()
        drawn = [
            (card, random.choice([False, True]))
            for card in random.sample(DECK, 3)
        ]

        topic_label = TOPICS[self.topic_key]
        q_display = question if question else "(Không đặt câu hỏi riêng)"
        view = PickCardView(
            owner_id=self.owner_id,
            topic_key=self.topic_key,
            question=question,
            drawn=drawn,
            direct_question_mode=False,
        )

        await interaction.response.send_message(
            f"Chủ đề: **{topic_label}**\n"
            f"Câu hỏi: *{q_display}*\n"
            "Mình đã trải 3 lá bài úp. Hãy chọn **1 trong 3 lá** bên dưới:",
            view=view,
        )


class PickCardView(discord.ui.View):
    def __init__(
        self,
        owner_id: int,
        topic_key: str,
        question: str,
        drawn: list[tuple[TarotCard, bool]],
        direct_question_mode: bool = False,
    ) -> None:
        super().__init__(timeout=180)
        self.owner_id = owner_id
        self.topic_key = topic_key
        self.question = question
        self.drawn = drawn
        self.direct_question_mode = direct_question_mode
        self.picked = False

    async def _pick(self, interaction: discord.Interaction, slot: int) -> None:
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message("Bạn chỉ có thể chọn ở lượt của mình.", ephemeral=True)
            return
        if self.picked:
            await interaction.response.send_message("Bạn đã chọn lá ở lượt này rồi.", ephemeral=True)
            return

        self.picked = True
        for child in self.children:
            if isinstance(child, discord.ui.Button):
                child.disabled = True

        card, is_reversed = self.drawn[slot]
        topic_label = TOPICS.get(self.topic_key, "Câu hỏi riêng")
        orientation = "Ngược" if is_reversed else "Xuôi"
        card_title = f"{card.vi_name} ({card.name})" if card.vi_name != card.name else card.name

        await interaction.response.edit_message(
            content=f"Bạn đã chọn **Lá {slot + 1}**.",
            view=self,
        )

        embed = discord.Embed(
            title=f"{card_title} — {orientation}",
            description=(
                f"Câu hỏi: *{self.question}*"
                if self.direct_question_mode
                else f"Chủ đề: **{topic_label}**"
            ),
            color=discord.Color.purple(),
        )

        if card.image and os.path.isfile(card.image):
            ext = os.path.splitext(card.image)[1].lower() or ".jpg"
            attach_name = f"card{ext}"
            file_arg = discord.File(card.image, filename=attach_name)
            embed.set_image(url=f"attachment://{attach_name}")
            await interaction.followup.send(embed=embed, file=file_arg)
        else:
            embed.add_field(
                name="Ảnh",
                value="Chưa tìm thấy file ảnh tương ứng trong `cards/`.",
                inline=False,
            )
            await interaction.followup.send(embed=embed)

        reading = await generate_reading_text(
            card,
            is_reversed,
            topic_label,
            self.question,
            direct_question_mode=self.direct_question_mode,
        )
        q_part = f"**Câu hỏi:** {self.question}\n" if self.question else ""
        await interaction.followup.send(
            f"🔮 **Thông điệp dành cho bạn**\n{q_part}{reading}"
        )

    @discord.ui.button(label="Lá 1", style=discord.ButtonStyle.primary)
    async def pick_1(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self._pick(interaction, 0)

    @discord.ui.button(label="Lá 2", style=discord.ButtonStyle.primary)
    async def pick_2(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self._pick(interaction, 1)

    @discord.ui.button(label="Lá 3", style=discord.ButtonStyle.primary)
    async def pick_3(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self._pick(interaction, 2)


class TopicView(discord.ui.View):
    def __init__(self, owner_id: int) -> None:
        super().__init__(timeout=180)
        self.owner_id = owner_id

    async def _open_modal(self, interaction: discord.Interaction, topic_key: str) -> None:
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message("Hãy gõ `tarot` để mở lượt của riêng bạn.", ephemeral=True)
            return
        await interaction.response.send_modal(QuestionModal(topic_key=topic_key, owner_id=self.owner_id))

    @discord.ui.button(label="❤️ Tình yêu", style=discord.ButtonStyle.secondary)
    async def love(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self._open_modal(interaction, "love")

    @discord.ui.button(label="💼 Sự nghiệp", style=discord.ButtonStyle.secondary)
    async def career(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self._open_modal(interaction, "career")

    @discord.ui.button(label="💰 Tài chính", style=discord.ButtonStyle.secondary)
    async def finance(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self._open_modal(interaction, "finance")

    @discord.ui.button(label="✨ Tổng quan", style=discord.ButtonStyle.secondary)
    async def general(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self._open_modal(interaction, "general")


def parse_tarot_message(content: str) -> tuple[str, str] | None:
    """
    Trả về:
      - ("topic", "") nếu người dùng chỉ gõ "tarot"
      - ("question", "<câu hỏi>") nếu người dùng gõ "tarot <câu hỏi>" hoặc "tarot hỏi <câu hỏi>"
      - None nếu không phải lệnh tarot
    """
    text = content.strip()
    lower = text.lower()
    if lower == "tarot":
        return ("topic", "")

    match = re.match(r"^tarot(?:\s+h[ỏo]i)?\s+(.+)$", text, flags=re.IGNORECASE | re.DOTALL)
    if match:
        question = re.sub(r"\s+", " ", match.group(1)).strip()
        if question:
            return ("question", question)
    return None


class TarotBot(commands.Bot):
    def __init__(self) -> None:
        intents = discord.Intents.default()
        intents.message_content = True
        super().__init__(command_prefix="!", intents=intents)

    async def on_message(self, message: discord.Message) -> None:
        if message.author.bot:
            return

        parsed = parse_tarot_message(message.content)
        if parsed is not None:
            mode, question = parsed
            if mode == "topic":
                await message.reply(
                    "Hôm nay bạn muốn xem Tarot về chủ đề nào?",
                    view=TopicView(owner_id=message.author.id),
                    mention_author=False,
                )
                return

            if len(DECK) < 3:
                await message.reply(
                    "Bộ bài trong `deck.json` cần ít nhất 3 lá để trải bài.",
                    mention_author=False,
                )
                return

            drawn = [
                (card, random.choice([False, True]))
                for card in random.sample(DECK, 3)
            ]
            view = PickCardView(
                owner_id=message.author.id,
                topic_key="general",
                question=question,
                drawn=drawn,
                direct_question_mode=True,
            )
            await message.reply(
                f"Câu hỏi của bạn: *{question}*\n"
                "Mình đã trải 3 lá bài úp. Hãy chọn **1 lá** để nhận câu trả lời:",
                view=view,
                mention_author=False,
            )
            return

        await self.process_commands(message)


bot = TarotBot()


def main() -> None:
    if not DISCORD_TOKEN:
        raise RuntimeError("Thiếu biến môi trường DISCORD_TOKEN.")
    start_health_server()
    print(f"Đã tải {len(DECK)} lá từ {DECK_PATH}.")
    bot.run(DISCORD_TOKEN)


if __name__ == "__main__":
    main()
