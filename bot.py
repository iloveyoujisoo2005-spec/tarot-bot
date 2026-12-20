import asyncio
import json
import os
import random
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
import discord
from discord.ext import commands
from google import genai
from google.genai import types

# --- Health check cho Render Free ---
class HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"Tarot Bot is running!")

    def log_message(self, format, *args):
        return

def run_health_server():
    port = int(os.environ.get("PORT", 10000))
    HTTPServer(("0.0.0.0", port), HealthHandler).serve_forever()

# --- Deck & Gemini ---
with open("deck.json", "r", encoding="utf-8") as f:
    DECK = json.load(f)

GEMINI_KEY = (os.environ.get("GEMINI_API_KEY") or "").strip()
ai_client = genai.Client(api_key=GEMINI_KEY) if GEMINI_KEY else None

BESTIE_SYSTEM_INSTRUCTION = (
    "Bạn là bạn thân xem Tarot trên Discord, nói chuyện tự nhiên, ấm áp, lầy nhẹ "
    "như hai đứa ngồi trà đá tán chuyện. Xưng 'mình' và gọi người chơi đúng tên hiển thị. "
    "Tuyệt đối không đọc lại định nghĩa kiểu từ điển, không mở đầu sáo rỗng, không lên lớp. "
    "Phản ứng thẳng vào câu hỏi trước, nối lá bài vào tâm trạng/chuyện của người chơi, "
    "nếu hỏi kết quả giải đấu/tương lai thì trêu nhẹ và nhắc khéo chỉ để giải trí, "
    "cuối cùng hỏi lại 1 câu ngắn để rủ rê tán tiếp."
)

MODEL_CANDIDATES = (
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
)

async def generate_tarot_reply(question: str | None, card: dict, user_name: str = "bạn") -> str:
    q_text = (question or "vận trình hôm nay").strip()
    if not ai_client:
        return (
            f"Ê {user_name}, chưa đọc được GEMINI_API_KEY nên tạm đọc lá nè: {card['meaning']} — "
            "bạn check lại biến môi trường trên Render rồi restart giúp mình nhé."
        )

    prompt = (
        f"Tên người chơi: {user_name}\n"
        f"Câu hỏi: \"{q_text}\"\n"
        f"Lá bài mở ra: {card['name']} ({card['orientation']})\n"
        f"Gợi ý vibe ngầm: {card['meaning']}\n\n"
        "Viết 3-5 câu tiếng Việt thật tự nhiên, thân thiết, kết thúc bằng 1 câu hỏi ngắn."
    )

    last_err = "unknown"
    for model_name in MODEL_CANDIDATES:
        try:
            res = await asyncio.to_thread(
                ai_client.models.generate_content,
                model=model_name,
                contents=prompt,
                config=types.GenerateContentConfig(
                    system_instruction=BESTIE_SYSTEM_INSTRUCTION,
                    temperature=0.9,
                ),
            )
            text = (res.text or "").strip()
            if text:
                return text
            last_err = f"{model_name}: empty response"
        except Exception as e:
            err_msg = str(e)
            print(f"[GEMINI ERR - {model_name}]: {err_msg}")
            last_err = f"{model_name}: {err_msg}"

    return (
        f"Ê {user_name}, gọi Gemini bị lỗi ({last_err[:150]}). "
        f"Tạm đọc nè: {card['meaning']} — rảnh kể mình nghe chuyện này đi."
    )

# --- Discord Bot ---
intents = discord.Intents.default()
intents.message_content = True
bot = commands.Bot(command_prefix="!", intents=intents)

def draw_pick_pool(k: int = 3):
    picked = random.sample(DECK, k=min(k, len(DECK)))
    pool = []
    for c in picked:
        rev = random.choice([False, True])
        pool.append({
            "name": c["name"],
            "is_reversed": rev,
            "orientation": "Ngược" if rev else "Xuôi",
            "meaning": c["reversed"] if rev else c["upright"],
        })
    return pool

def build_pick_embed(user_name: str, question: str | None) -> discord.Embed:
    desc = f"**Câu hỏi:** {question[:200]}\n\n" if question else ""
    desc += f"Chọn **1 trong 3 lá** đi {user_name} (hết hạn sau 2 phút)."
    return discord.Embed(
        title=f"🔮 Trải bài cho {user_name}",
        description=desc,
        color=0x7B2CBF,
    )

class AfterRevealView(discord.ui.View):
    def __init__(self, author_id: int, question: str | None = None):
        super().__init__(timeout=180)
        self.author_id = author_id
        self.question = question

    @discord.ui.button(label="🔄 Bốc kèo khác", style=discord.ButtonStyle.secondary)
    async def redraw(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "Kèo này của người khác, gõ `!tarot` để tự mở nhé!",
                ephemeral=True,
            )
            return

        pool = draw_pick_pool(3)
        user_name = interaction.user.display_name
        embed = build_pick_embed(user_name, self.question)
        view = PickThreeView(self.author_id, pool, question=self.question)
        await interaction.response.edit_message(embed=embed, view=view)
        self.stop()

class PickThreeView(discord.ui.View):
    def __init__(self, author_id: int, pool: list, question: str | None = None):
        super().__init__(timeout=120)
        self.author_id = author_id
        self.pool = pool
        self.question = question

    async def _reveal(self, interaction: discord.Interaction, index: int):
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "Trải bài này của người khác, gõ `!tarot` để tự bốc nhé!",
                ephemeral=True,
            )
            return

        await interaction.response.defer()
        chosen = self.pool[index]
        user_name = interaction.user.display_name
        reading = await generate_tarot_reply(self.question, chosen, user_name=user_name)

        others = [
            f"Lá {i+1}: {c['name']} ({c['orientation']})"
            for i, c in enumerate(self.pool)
            if i != index
        ]

        lines = []
        if self.question:
            lines.append(f"**Câu hỏi:** {self.question[:200]}")
        lines.append(f"**Lá {index+1} — {chosen['name']} ({chosen['orientation']})**")
        lines.append(reading)
        lines.append("*Lá còn lại:* " + " • ".join(others))

        embed = discord.Embed(
            title=f"🔮 {user_name} mở bài",
            description="\n\n".join(lines),
            color=0x9D4EDD,
        )
        await interaction.edit_original_response(
            embed=embed,
            view=AfterRevealView(self.author_id, question=self.question),
        )
        self.stop()

    @discord.ui.button(label="🃏 Lá 1", style=discord.ButtonStyle.primary)
    async def pick_1(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._reveal(interaction, 0)

    @discord.ui.button(label="🃏 Lá 2", style=discord.ButtonStyle.primary)
    async def pick_2(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._reveal(interaction, 1)

    @discord.ui.button(label="🃏 Lá 3", style=discord.ButtonStyle.primary)
    async def pick_3(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._reveal(interaction, 2)

@bot.command(name="tarot")
async def tarot(ctx, *, question: str | None = None):
    pool = draw_pick_pool(3)
    user_name = ctx.author.display_name
    embed = build_pick_embed(user_name, question)
    await ctx.send(embed=embed, view=PickThreeView(ctx.author.id, pool, question))

@bot.event
async def on_message(message):
    if message.author.bot:
        return
    lower = message.content.lower()
    mentioned = bot.user in message.mentions if bot.user else False
    if not message.content.startswith("!") and (mentioned or "tarot" in lower):
        pool = draw_pick_pool(3)
        user_name = message.author.display_name
        embed = build_pick_embed(user_name, message.content)
        await message.reply(
            embed=embed,
            view=PickThreeView(message.author.id, pool, message.content),
            mention_author=False,
        )
        return
    await bot.process_commands(message)

if __name__ == "__main__":
    threading.Thread(target=run_health_server, daemon=True).start()
    bot.run(os.environ["DISCORD_TOKEN"])
