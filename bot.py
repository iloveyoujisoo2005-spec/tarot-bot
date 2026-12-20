import json
import os
import random
import discord
from discord.ext import commands

TAROT_DECK = json.loads("""
[
  {
    "name": "The Fool",
    "vi": "Kẻ Khờ",
    "upright": "Khởi đầu mới, liều lĩnh đúng lúc, mở trang chưa từng đi qua.",
    "reversed": "Đang hăng quá đà hoặc chần chừ đứng ngoài không dám bước."
  },
  {
    "name": "The Magician",
    "vi": "Nhà Ảo Thuật",
    "upright": "Đồ nghề đủ hết rồi, chủ động bắt tay vào việc sẽ ra kết quả.",
    "reversed": "Ý tưởng nhiều nhưng phân tán, làm nửa chừng rồi bỏ ngỏ."
  },
  {
    "name": "The High Priestess",
    "vi": "Nữ Tư Tế",
    "upright": "Im lặng một nhịp, nghe trực giác và giữ kín quân bài của mình.",
    "reversed": "Tự bịt tai với linh cảm hoặc đoán mò quá mức."
  },
  {
    "name": "The Empress",
    "vi": "Hoàng Hậu",
    "upright": "Nuôi dưỡng, sung túc, sáng tạo mượt mà và đủ đầy năng lượng.",
    "reversed": "Lo cho người khác riết quên thở, dễ kiệt sức hoặc chiều chuộng quá đà."
  },
  {
    "name": "The Emperor",
    "vi": "Hoàng Đế",
    "upright": "Thế trận vững vàng, kỷ luật rõ ràng, vào form lãnh đạo.",
    "reversed": "Cứng nhắc, thích kiểm soát hoặc thiếu linh hoạt."
  },
  {
    "name": "The Hierophant",
    "vi": "Giáo Hoàng",
    "upright": "Đi theo chuẩn mực, học từ người có kinh nghiệm hoặc khuôn mẫu uy tín.",
    "reversed": "Rập khuôn máy móc hoặc cố tình đi ngược lối mòn cho khác."
  },
  {
    "name": "The Lovers",
    "vi": "Những Người Yêu Nhau",
    "upright": "Đồng điệu, gắn kết, chọn điều thật sự hợp với trái tim mình.",
    "reversed": "Lưỡng lự, lệch nhịp hoặc né tránh một lựa chọn quan trọng."
  },
  {
    "name": "The Chariot",
    "vi": "Cỗ Xe",
    "upright": "Bứt tốc, tập trung cao độ, giữ tay lái vững để cán đích.",
    "reversed": "Mất lái, kéo co nội tâm hoặc đốt giai đoạn."
  },
  {
    "name": "Strength",
    "vi": "Sức Mạnh",
    "upright": "Mềm mỏng mà bền bỉ, tự chủ cảm xúc không cần gồng.",
    "reversed": "Cạn pin, dễ tự ti hoặc nóng nảy mất kiểm soát."
  },
  {
    "name": "The Hermit",
    "vi": "Ẩn Sĩ",
    "upright": "Lùi lại một bước để chiêm nghiệm và tự tìm câu trả lời.",
    "reversed": "Tự cô lập quá mức, khép cửa hoặc trốn tránh thực tế."
  },
  {
    "name": "Wheel of Fortune",
    "vi": "Bánh Xe Vận Mệnh",
    "upright": "Xoay chiều, cơ hội bất ngờ, nhịp đời đổi sang trang mới.",
    "reversed": "Kẹt nhịp, gặp biến cố ngoài dự tính nhưng vẫn có thể thích nghi."
  },
  {
    "name": "Justice",
    "vi": "Công Lý",
    "upright": "Sòng phẳng, rõ trắng đen, nhân quả trả đúng phần.",
    "reversed": "Thiên vị, né trách nhiệm hoặc cân đo thiếu công bằng."
  },
  {
    "name": "The Hanged Man",
    "vi": "Người Treo Ngược",
    "upright": "Đổi góc nhìn, tạm dừng có chủ đích để thấy bức tranh thật.",
    "reversed": "Mắc kẹt vô ích, cố chấp giữ thế cũ dù không còn tác dụng."
  },
  {
    "name": "Death",
    "vi": "Cái Chết",
    "upright": "Khép lại một chu kỳ, chuyển hóa mạnh mẽ để cái mới mọc lên.",
    "reversed": "Níu giữ cái cũ, sợ đổi thay nên tự làm mình trì trệ."
  },
  {
    "name": "Temperance",
    "vi": "Tiết Chế",
    "upright": "Cân bằng, dung hòa, kiên nhẫn pha trộn mọi thứ vừa vặn.",
    "reversed": "Cực đoan, thiếu tiết chế hoặc mất nhịp điều độ."
  },
  {
    "name": "The Devil",
    "vi": "Ác Quỷ",
    "upright": "Ràng buộc, cám dỗ, thói quen xấu hoặc mối quan hệ bám víu.",
    "reversed": "Nhận ra xiềng xích, bắt đầu gỡ rối và giành lại quyền tự chủ."
  },
  {
    "name": "The Tower",
    "vi": "Tòa Tháp",
    "upright": "Sụp đổ đột ngột, phá vỡ ảo tưởng để dọn đường xây lại.",
    "reversed": "Trì hoãn cú hích cần thiết hoặc rung lắc nhẹ nhưng vẫn cảnh báo."
  },
  {
    "name": "The Star",
    "vi": "Ngôi Sao",
    "upright": "Hy vọng, chữa lành, có ánh sáng dẫn đường sau cơn bão.",
    "reversed": "Mất niềm tin tạm thời, chán nản hoặc nhìn đâu cũng thấy xa."
  },
  {
    "name": "The Moon",
    "vi": "Mặt Trăng",
    "upright": "Mơ hồ, ám ảnh, nhiều lớp nghĩa — đừng vội kết luận lúc này.",
    "reversed": "Sương mù dần tan, sự thật lộ diện bớt hoang mang."
  },
  {
    "name": "The Sun",
    "vi": "Mặt Trời",
    "upright": "Rõ ràng, rực rỡ, thành tựu và năng lượng tích cực lan tỏa.",
    "reversed": "Hào quang bị che bớt, hơi mệt hoặc kỳ vọng hơi cao."
  },
  {
    "name": "Judgement",
    "vi": "Phán Xét",
    "upright": "Thức tỉnh, tổng kết chặng đường, nghe đúng tiếng gọi bên trong.",
    "reversed": "Tự phán xét gay gắt, chần chừ hoặc bỏ lỡ tín hiệu quan trọng."
  },
  {
    "name": "The World",
    "vi": "Thế Giới",
    "upright": "Hoàn tất, trọn vẹn, khép lại đẹp để sang một vòng mới.",
    "reversed": "Còn một bước cuối chưa khép, thiếu chút hoàn thiện để chốt sổ."
  }
]
""")

TOPIC_RULES = {
    "love": {
        "keywords": ["yêu", "ny", "người yêu", "crush", "tình cảm", "rep", "quay lại", "chia tay", "mập mờ"],
        "focus": "nhịp cảm xúc và sự rõ ràng giữa hai bên",
        "action": "kiểm tra xem bạn đang muốn gắn kết thật hay chỉ sợ cô đơn trước khi nhắn.",
    },
    "work_study": {
        "keywords": ["thi", "điểm", "học", "bài", "deadline", "việc", "làm", "nghỉ", "dự án", "pv"],
        "focus": "cách phân bổ sức và thứ tự ưu tiên",
        "action": "chốt 1 đầu việc nhỏ nhất có thể hoàn thành trong 30 phút tới.",
    },
    "money": {
        "keywords": ["tiền", "mua", "chi", "lương", "đầu tư", "nợ", "lời", "lỗ"],
        "focus": "dòng tiền và mức độ chịu rủi ro",
        "action": "đặt hạn mức trần trước khi chốt giao dịch, tránh mua theo cảm hứng.",
    },
    "timing": {
        "keywords": ["mai", "hôm nay", "tuần này", "khi nào", "nên làm gì", "sắp tới"],
        "focus": "nhịp hành động ngắn hạn",
        "action": "chọn 1 việc cần dứt điểm và 1 việc nên hoãn lại sang lúc khác.",
    },
}


def detect_topic(question: str) -> str:
    q = question.lower()
    for topic, cfg in TOPIC_RULES.items():
        if any(k in q for k in cfg["keywords"]):
            return topic
    return "general"


def build_reading(question: str, card: dict, orientation: str) -> str:
    is_upright = orientation == "upright"
    orientation_vi = "Xuôi" if is_upright else "Ngược"
    meaning = card["upright"] if is_upright else card["reversed"]
    topic = detect_topic(question)

    if topic in TOPIC_RULES:
        cfg = TOPIC_RULES[topic]
        context_line = f"Áp vào {cfg['focus']}: {meaning.rstrip('.')}."
        action_line = f"Nên làm: {cfg['action']}"
    else:
        context_line = f"Áp vào câu hỏi của bạn: {meaning.rstrip('.')}."
        action_line = "Nên làm: quan sát thêm 1 tín hiệu thực tế rồi mới chốt quyết định."

    if is_upright:
        angle = "Lá này ủng hộ việc đi thẳng vào trọng tâm thay vì đoán thêm."
    else:
        angle = "Chiều ngược nhắc bạn rà lại điểm nghẽn bên trong trước khi tăng tốc."

    return (
        f"**{card['name']} ({card['vi']}) — {orientation_vi}**\n"
        f"• {context_line}\n"
        f"• {angle}\n"
        f"• {action_line}"
    )


class PickCardView(discord.ui.View):
    def __init__(self, author_id: int, question: str, choices: list[tuple[dict, str]]):
        super().__init__(timeout=120)
        self.author_id = author_id
        self.question = question
        self.choices = choices

    async def _handle_pick(self, interaction: discord.Interaction, index: int):
        if interaction.user.id != self.author_id:
            await interaction.response.send_message("Lượt này của người đặt câu hỏi nhé.", ephemeral=True)
            return

        card, orientation = self.choices[index]
        reading = build_reading(self.question, card, orientation)

        embed = discord.Embed(
            title="🔮 Thông điệp dành cho bạn",
            description=f"**Câu hỏi:** {self.question}\n\n{reading}",
            color=discord.Color.blurple(),
        )
        embed.set_footer(text=f"Bạn đã chọn Lá {index + 1}")
        for item in self.children:
            item.disabled = True
        await interaction.response.edit_message(content=f"Bạn đã chọn **Lá {index + 1}**.", embed=embed, view=self)

    @discord.ui.button(label="Lá 1", style=discord.ButtonStyle.secondary)
    async def pick_1(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._handle_pick(interaction, 0)

    @discord.ui.button(label="Lá 2", style=discord.ButtonStyle.secondary)
    async def pick_2(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._handle_pick(interaction, 1)

    @discord.ui.button(label="Lá 3", style=discord.ButtonStyle.secondary)
    async def pick_3(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._handle_pick(interaction, 2)


intents = discord.Intents.default()
intents.message_content = True
bot = commands.Bot(command_prefix="", intents=intents)


@bot.command(name="tarot")
async def tarot_cmd(ctx: commands.Context, *, question: str = None):
    if not question:
        await ctx.send("Dùng: `tarot <câu hỏi>` — ví dụ: `tarot mai t nên làm gì`")
        return

    sampled = random.sample(TAROT_DECK, 3)
    choices = [(card, random.choice(["upright", "reversed"])) for card in sampled]
    view = PickCardView(ctx.author.id, question, choices)
    await ctx.send(f"Câu hỏi: **{question}**\nChọn 1 lá để mở thông điệp:", view=view)


if __name__ == "__main__":
    token = os.getenv("DISCORD_BOT_TOKEN")
    if not token:
        raise ValueError("Chưa tìm thấy biến môi trường DISCORD_BOT_TOKEN trên Render!")
    bot.run(token)
