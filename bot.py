import json
import os
import random
import discord
from discord.ext import commands

with open("deck.json", "r", encoding="utf-8") as f:
    DECK = json.load(f)

intents = discord.Intents.default()
intents.message_content = True

bot = commands.Bot(command_prefix="!", intents=intents)

def draw_cards(count: int = 1):
    count = max(1, min(count, 5))
    drawn = random.sample(DECK, k=min(count, len(DECK)))
    lines = []
    for i, card in enumerate(drawn, start=1):
        is_reversed = random.choice([False, True])
        orientation = "Ngược (Reversed)" if is_reversed else "Xuôi (Upright)"
        meaning = card["reversed"] if is_reversed else card["upright"]
        lines.append(f"**{i}. {card['name']}** — *{orientation}*\n{meaning}")
    return "\n\n".join(lines)

@bot.command(name="tarot")
async def tarot(ctx, count: int = 1):
    embed = discord.Embed(
        title="🔮 Trải bài Tarot",
        description=draw_cards(count),
        color=0x7B2CBF,
    )
    await ctx.send(embed=embed)

@bot.event
async def on_message(message):
    if message.author.bot:
        return

    content_lower = message.content.lower()
    mentioned = bot.user in message.mentions if bot.user else False

    if not message.content.startswith("!") and (mentioned or "tarot" in content_lower):
        count = 3 if any(k in content_lower for k in ["3 lá", "ba lá", "tương lai", "vô địch"]) else 1
        embed = discord.Embed(
            title=f"🔮 Quẻ giải trí cho {message.author.display_name}",
            description=(
                f"*Câu hỏi:* {message.content[:200]}\n\n"
                f"{draw_cards(count)}\n\n"
                f"*Lưu ý: Tarot chỉ mang tính giải trí/ẩn dụ, không dự đoán chính xác kết quả.*"
            ),
            color=0x7B2CBF,
        )
        await message.reply(embed=embed, mention_author=False)
        return

    await bot.process_commands(message)

if __name__ == "__main__":
    token = os.environ["DISCORD_TOKEN"]
    bot.run(token)
