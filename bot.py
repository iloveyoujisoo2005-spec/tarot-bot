import asyncio
import json
import os
import random
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
import discord
from discord.ext import commands
from google import genai

# --- Phần giữ cổng HTTP cho Render Free (Web Service) ---
class HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"Tarot Bot is running!")

    def log_message(self, format, *args):
        return

def run_health_server():
    port = int(os.environ.get("PORT", 10000))
    server = HTTPServer(("0.0.0.0", port), HealthHandler)
    server.serve_forever()

# --- Khởi tạo dữ liệu & AI Gemini ---
with open("deck.json", "r", encoding="utf-8") as f:
    DECK = json.load(f)

GEMINI_KEY = os.environ.get("GEMINI_API_KEY")
ai_client = genai.Client(api_key=GEMINI_KEY) if GEMINI_KEY else None

async def generate_tarot_reply(question: str | None, card: dict) -> str:
    if not ai_client or not question:
        return card["meaning"]

    prompt = (
        f"Bạn là một bot Tarot trên Discord, tính cách hơi bí ẩn, duyên dáng và hài hước.\n"
        f"Người chơi hỏi: \"{question}\"\n"
        f"Họ vừa rút được lá bài: {card['name']} ({card['orientation']}).\n"
        f"Ý nghĩa gốc: {card['meaning']}\n\n"
        f"Hãy trả lời ngắn gọn (3-4 câu), liên kết trực tiếp lá bài với câu hỏi một cách tự nhiên bằng tiếng Việt. "
        f"Nếu câu hỏi hỏi về tương lai/kết quả cụ thể (như ai vô địch), hãy luận giải theo hướng ẩn dụ/tâm linh vui vẻ "
        f"và nhắc nhẹ đây chỉ là trải bài giải trí."
    )

    try:
        res = await asyncio.to_thread(
            ai_client.models.generate_content,
            model="gemini-2.5-flash",
            contents=prompt,
        )
        return res.text.strip()
    except Exception:
        return card["meaning"]

# --- Phần Bot Discord ---
intents = discord.Intents.default()
intents.message_content = True

bot = commands.Bot(command_prefix="!", intents=intents)

def draw_pick_pool(k: int = 3):
    picked = random.sample(DECK, k=min(k, len(DECK)))
    pool = []
    for card in picked:
        is_reversed = random.choice([False, True])
        pool.append({
            "name": card["name"],
            "is_reversed": is_reversed,
            "orientation": "Ngược (Reversed)" if is_reversed else "Xuôi (Upright)",
            "meaning": card["reversed"] if is_reversed else card["upright"],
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
                "Trải bài này của người khác, bạn hãy gõ `!tarot` để tự chọn nhé!",
                ephemeral=True,
            )
            return

        await interaction.response.defer()

        chosen = self.pool[index]
        for child in self.children:
            child.disabled = True

        reading = await generate_tarot_reply(self.question, chosen)

        others = [
            f"Lá {i+1}: **{c['name']}** ({'Ngược' if c['is_reversed'] else 'Xuôi'})"
            for i, c in enumerate(self.pool)
            if i != index
        ]

        desc_parts = []
        if self.question:
            desc_parts.append(f"*Câu hỏi:* {self.question[:200]}")
        desc_parts.append(
            f"Bạn đã chọn **Lá {index+1}: {chosen['name']}** — *{chosen['orientation']}*\n\n"
            f"{reading}"
        )
        desc_parts.append("2 lá còn lại: " + " | ".join(others))

        embed = discord.Embed(
            title=f"🔮 Kết quả chọn bài của {interaction.user.display_name}",
            description="\n\n".join(desc_parts),
            color=0x9D4EDD,
        )
        await interaction.edit_original_response(embed=embed, view=self)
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

    async def on_timeout(self):
        for child in self.children:
            child.disabled = True

@bot.command(name="tarot")
async def tarot(ctx, *, question: str | None = None):
    pool = draw_pick_pool(3)
    desc = "Hãy bấm chọn **1 trong 3 lá úp** bên dưới (hết hạn sau 2 phút)."
    if question:
        desc = f"*Câu hỏi:* {question[:200]}\n\n" + desc

    embed = discord.Embed(
        title=f"🔮 Chọn 1 trong 3 lá cho {ctx.author.display_name}",
        description=desc,
        color=0x7B2CBF,
    )
    view = PickThreeView(ctx.author.id, pool, question=question)
    await ctx.send(embed=embed, view=view)

@bot.event
async def on_message(message):
    if message.author.bot:
        return

    content_lower = message.content.lower()
    mentioned = bot.user in message.mentions if bot.user else False

    if not message.content.startswith("!") and (mentioned or "tarot" in content_lower):
        pool = draw_pick_pool(3)
        embed = discord.Embed(
            title=f"🔮 Chọn 1 trong 3 lá cho {message.author.display_name}",
            description=(
                f"*Câu hỏi:* {message.content[:200]}\n\n"
                "Hãy bấm chọn **1 trong 3 lá úp** bên dưới (hết hạn sau 2 phút)."
            ),
            color=0x7B2CBF,
        )
        view = PickThreeView(message.author.id, pool, question=message.content)
        await message.reply(embed=embed, view=view, mention_author=False)
        return

    await bot.process_commands(message)

if __name__ == "__main__":
    threading.Thread(target=run_health_server, daemon=True).start()
    token = os.environ["DISCORD_TOKEN"]
    bot.run(token)
