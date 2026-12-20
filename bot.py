import asyncio
import json
import os
import random
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
import discord
from discord.ext import commands
from google import genai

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

async def generate_tarot_reply(question: str | None, card: dict) -> str:
    q_text = (question or "vận trình hôm nay").strip()
    if not ai_client:
        return f"AI lỗi (thiếu GEMINI_API_KEY). Đọc tạm: {card['meaning']}"

    prompt = (
        "Bạn là một người xem Tarot trên Discord nói chuyện tự nhiên như bạn thân, "
        "có duyên, hơi lầy nhẹ, KHÔNG văn mẫu sáo rỗng, KHÔNG liệt kê kiểu từ điển.\n"
        f"Người chơi hỏi: \"{q_text}\"\n"
        f"Lá bài vừa mở: {card['name']} ({card['orientation']})\n"
        f"Gợi ý nghĩa: {card['meaning']}\n\n"
        "Yêu cầu:\n"
        "- Trả lời 3-5 câu tiếng Việt tự nhiên, phản ứng thẳng vào câu hỏi trước rồi mới cài lá bài.\n"
        "- Nếu hỏi kiểu ai vô địch/thắng giải, hãy trêu/cà khịa nhẹ kiểu 'bài không chốt tên đội nhưng vibe là...', "
        "nhắc khéo đây chỉ là trải bài giải trí.\n"
        "- Đừng lặp lại nguyên văn câu 'Ý nghĩa gốc'."
    )

    last_err = "unknown"
    for model_name in ("gemini-2.5-flash", "gemini-2.0-flash"):
        try:
            res = await asyncio.to_thread(
                ai_client.models.generate_content,
                model=model_name,
                contents=prompt,
            )
            text = (res.text or "").strip()
            if text:
                return text
            last_err = f"{model_name}: empty response"
        except Exception as e:
            err_msg = str(e)
            print(f"[GEMINI ERR - {model_name}]: {err_msg}")
            last_err = f"{model_name}: {err_msg}"

    return f"AI lỗi ({last_err[:160]}). Đọc tạm: {card['meaning']}"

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
        reading = await generate_tarot_reply(self.question, chosen)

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
            title=f"🔮 {interaction.user.display_name} mở bài",
            description="\n\n".join(lines),
            color=0x9D4EDD,
        )
        await interaction.edit_original_response(embed=embed, view=None)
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
    desc = f"**Câu hỏi:** {question[:200]}\n\n" if question else ""
    desc += "Chọn **1 trong 3 lá** bên dưới (2 phút)."
    embed = discord.Embed(
        title=f"🔮 Trải bài cho {ctx.author.display_name}",
        description=desc,
        color=0x7B2CBF,
    )
    await ctx.send(embed=embed, view=PickThreeView(ctx.author.id, pool, question))

@bot.event
async def on_message(message):
    if message.author.bot:
        return
    lower = message.content.lower()
    mentioned = bot.user in message.mentions if bot.user else False
    if not message.content.startswith("!") and (mentioned or "tarot" in lower):
        pool = draw_pick_pool(3)
        embed = discord.Embed(
            title=f"🔮 Trải bài cho {message.author.display_name}",
            description=f"**Câu hỏi:** {message.content[:200]}\n\nChọn **1 trong 3 lá** bên dưới (2 phút).",
            color=0x7B2CBF,
        )
        await message.reply(embed=embed, view=PickThreeView(message.author.id, pool, message.content), mention_author=False)
        return
    await bot.process_commands(message)

if __name__ == "__main__":
    threading.Thread(target=run_health_server, daemon=True).start()
    bot.run(os.environ["DISCORD_TOKEN"])
