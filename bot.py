import asyncio
import json
import os
import random
import re
import threading
import unicodedata
import urllib.error
import urllib.request
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import discord
from discord.ext import commands

try:
    from google import genai
except ImportError:  # pragma: no cover
    genai = None

from reading_engine import ReadingEngine

DECK_PATH = "deck.json"
CARDS_DIR = "cards"
DISCORD_TOKEN = os.getenv("DISCORD_TOKEN", "").strip()
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b").strip() or "openai/gpt-oss-120b"
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"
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


def _call_groq_sync(prompt: str) -> str:
    payload = {
        "model": GROQ_MODEL,
        "messages": [
            {
                "role": "system",
                "content": (
                    "Bạn là người giải bài Tarot bằng tiếng Việt. "
                    "Trả lời tự nhiên, tinh tế, ngắn gọn, bám sát lá bài, chiều xuôi/ngược và câu hỏi của người dùng."
                ),
            },
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.8,
        "max_tokens": 500,
    }
    req = urllib.request.Request(
        "https://api.groq.com/openai/v1/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {GROQ_API_KEY}",
            "Content-Type": "application/json",
            "User-Agent": "ChiChiiTarotBot/1.0",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Groq HTTP {exc.code}: {body}") from exc

    choices = data.get("choices") or []
    if not choices:
        raise RuntimeError("Groq trả về choices rỗng.")
    content = (choices[0].get("message") or {}).get("content", "").strip()
    if not content:
        raise RuntimeError("Groq trả về nội dung rỗng.")
    return content


async def generate_tarot_reading(
    card: TarotCard,
    is_reversed: bool,
    topic_label: str,
    question: str,
    direct_question_mode: bool,
) -> str:
    orientation = "Ngược" if is_reversed else "Xuôi"
    card_title = f"{card.vi_name} ({card.name})" if card.vi_name != card.name else card.name
    base_meaning = card.reversed if is_reversed else card.upright

    prompt = (
        f"Lá bài: {card_title} — {orientation}\n"
        f"Chủ đề: {topic_label}\n"
        f"Ý nghĩa nền tảng: {base_meaning or 'Không có'}\n"
        f"Câu hỏi: {question if (direct_question_mode and question) else 'Thông điệp tự do hôm nay'}\n"
        "Hãy giải nghĩa ngắn gọn, có liên hệ trực tiếp tới câu hỏi (nếu có) và gợi ý hành động thực tế."
    )

    if GROQ_API_KEY:
        try:
            return await asyncio.to_thread(_call_groq_sync, prompt)
        except Exception as exc:
            print(f"Groq error ({type(exc).__name__}): {exc!r}", flush=True)

    if gemini_client is not None:
        try:
            return await reading_engine.generate_reading_text(
                card,
                is_reversed,
                topic_label,
                question,
                direct_question_mode=direct_question_mode,
            )
        except Exception as exc:
            print(f"Gemini fallback ({type(exc).__name__}): {exc!r}", flush=True)

    return reading_engine.build_smart_fallback(
        card_title=card_title,
        card_name=card.name,
        orientation=orientation,
        base_meaning=base_meaning,
        topic_label=topic_label,
        question=question,
        direct_question_mode=direct_question_mode,
    )


DECK: list[TarotCard] = load_deck()
gemini_client = genai.Client(api_key=GEMINI_API_KEY) if (genai and GEMINI_API_KEY) else None

if GROQ_API_KEY:
    print(f"INFO: Sẽ ưu tiên Groq (model={GROQ_MODEL}).", flush=True)
else:
    print("WARN: Thiếu GROQ_API_KEY.", flush=True)

if genai is None:
    print("WARN: Chưa cài google-genai (genai is None).", flush=True)
elif not GEMINI_API_KEY:
    print("WARN: Thiếu GEMINI_API_KEY.", flush=True)
else:
    print(f"INFO: Đã khởi tạo gemini_client fallback (model={GEMINI_MODEL}).", flush=True)

reading_engine = ReadingEngine(
    gemini_client=gemini_client,
    model=GEMINI_MODEL,
    timeout_seconds=15.0,
    max_concurrency=4,
    cache_ttl_seconds=300.0,
)


def start_health_server() -> None:
    class HealthHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(b"OK")

        def do_HEAD(self) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()

        def log_message(self, format: str, *args: Any) -> None:
            return

    def _serve() -> None:
        server = ThreadingHTTPServer(("0.0.0.0", PORT), HealthHandler)
        print(f"Health server đang lắng nghe cổng {PORT}.", flush=True)
        server.serve_forever()

    thread = threading.Thread(target=_serve, daemon=True)
    thread.start()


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

        for slot in range(len(self.drawn)):
            button = discord.ui.Button(
                label=f"Lá {slot + 1}",
                style=discord.ButtonStyle.primary,
                row=0 if slot < 3 else 1,
            )

            async def _callback(interaction: discord.Interaction, idx: int = slot) -> None:
                await self._pick(interaction, idx)

            button.callback = _callback
            self.add_item(button)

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
        topic_label = TOPICS.get(self.topic_key, "Thông điệp hôm nay")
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
                if self.direct_question_mode and self.question
                else "Thông điệp ngẫu nhiên dành cho bạn"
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

        reading = await generate_tarot_reading(
            card=card,
            is_reversed=is_reversed,
            topic_label=topic_label,
            question=self.question,
            direct_question_mode=self.direct_question_mode,
        )

        q_part = f"**Câu hỏi:** {self.question}\n" if self.question else ""
        await interaction.followup.send(
            f"🔮 **Thông điệp dành cho bạn**\n{q_part}{reading}"
        )


def parse_tarot_message(content: str) -> tuple[str, str] | None:
    text = content.strip()
    lower = text.lower()
    if lower == "tarot":
        return ("free", "")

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
            if mode == "free":
                card_count = 6
                if len(DECK) < card_count:
                    await message.reply(
                        f"Bộ bài trong `deck.json` cần ít nhất {card_count} lá để trải bài.",
                        mention_author=False,
                    )
                    return

                drawn = [
                    (card, random.choice([False, True]))
                    for card in random.sample(DECK, card_count)
                ]
                view = PickCardView(
                    owner_id=message.author.id,
                    topic_key="general",
                    question="",
                    drawn=drawn,
                    direct_question_mode=False,
                )
                await message.reply(
                    "Mình đã trải **6 lá bài úp**. Chọn **1 lá** để nhận thông điệp của bạn:",
                    view=view,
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
    print(f"Đã tải {len(DECK)} lá từ {DECK_PATH}.", flush=True)
    bot.run(DISCORD_TOKEN)


if __name__ == "__main__":
    main()
