import asyncio
import re
import time
from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class TarotCardLike(Protocol):
    index: int
    name: str
    vi_name: str
    upright: str
    reversed: str


class ReadingEngine:
    def __init__(
        self,
        gemini_client: Any = None,
        model: str = "gemini-2.5-flash",
        timeout_seconds: float = 15.0,
        max_concurrency: int = 4,
        cache_ttl_seconds: float = 300.0,
        cache_max_size: int = 256,
    ) -> None:
        self.gemini_client = gemini_client
        self.model = model
        self.timeout_seconds = timeout_seconds
        self._semaphore = asyncio.Semaphore(max(1, max_concurrency))
        self._cache_ttl = max(0.0, cache_ttl_seconds)
        self._cache_max_size = max(16, cache_max_size)
        self._cache: dict[tuple[int, bool, bool, str, str], tuple[float, str]] = {}

    @staticmethod
    def normalize_question(question: str) -> str:
        return re.sub(r"\s+", " ", question or "").strip()

    @classmethod
    def extract_subject(cls, question: str) -> str:
        q = cls.normalize_question(question).rstrip("?!.")
        q_low = q.lower()

        patterns = [
            r"^(?:ai sẽ|đội nào|bên nào|người nào)\s+(?:là\s+)?(?:người\s+)?(?:vô địch|thắng|giải|đỗ|qua)?\s*(.+)$",
            r"^(?:ngày mai|hôm nay|tuần này|tháng này)?\s*(?:của\s+(?:tôi|mình))?\s*(?:có\s+)?(may mắn|thuận lợi|ổn)\s*(?:không)?$",
            r"^(?:mình|tôi|bạn)?\s*(?:có\s+nên|nên)\s+(.+?)(?:\s+không)?$",
            r"^(?:khi nào|bao giờ)\s+(.+)$",
        ]
        for pat in patterns:
            match = re.match(pat, q_low)
            if match:
                sub = match.group(1).strip()
                if sub:
                    return sub
        return q

    @staticmethod
    def classify_question(question: str) -> str:
        q_low = question.lower()
        if any(
            k in q_low
            for k in (
                "may mắn không",
                "có không",
                "được không",
                "thành công không",
                "đỗ không",
                "qua không",
                "ổn không",
            )
        ):
            return "yes_no_luck"
        if "nên" in q_low and "không" in q_low:
            return "should_do"
        if any(k in q_low for k in ("ai sẽ", "đội nào", "bên nào", "vô địch", "thắng")):
            return "who_winner"
        if any(k in q_low for k in ("khi nào", "bao giờ")):
            return "when"
        return "open"

    @staticmethod
    def why_card_for_question(
        card_title: str,
        orientation: str,
        question: str,
        topic_label: str,
        direct_question_mode: bool,
    ) -> str:
        q = question.strip()
        target = f'câu hỏi "{q}"' if (direct_question_mode and q) else f"chủ đề {topic_label}"

        if orientation == "Ngược":
            return (
                f"Vì sao lá **{card_title}** xuất hiện cho {target}: lá này gắn với quy tắc, "
                f"cán cân và nhân–quả; khi **Ngược**, nó phản ánh sự lệch pha, thiếu dữ kiện "
                f"hoặc biến số chưa rõ ràng nên kết quả khó chốt cứng."
            )
        return (
            f"Vì sao lá **{card_title}** xuất hiện cho {target}: lá này đại diện cho sự đánh giá, "
            f"tính nhất quán và hệ quả thực tế; nó kéo sự chú ý của bạn về năng lực và bối cảnh "
            f"đang vận hành."
        )

    @classmethod
    def build_smart_fallback(
        cls,
        card_title: str,
        orientation: str,
        base_meaning: str,
        topic_label: str,
        question: str,
        direct_question_mode: bool,
    ) -> str:
        q = cls.normalize_question(question)
        meaning_clean = base_meaning.rstrip(". ")
        subject = cls.extract_subject(q) if q else topic_label
        why_line = cls.why_card_for_question(
            card_title=card_title,
            orientation=orientation,
            question=q,
            topic_label=topic_label,
            direct_question_mode=direct_question_mode,
        )

        if not q:
            return (
                f"**Ý nghĩa ({orientation}):** {meaning_clean}.\n"
                f"{why_line}\n"
                f"Hành động: đối chiếu lá **{card_title}** với tình huống của bạn trong 7 ngày tới."
            )

        q_type = cls.classify_question(q)

        if q_type == "yes_no_luck":
            ans = (
                f"**Chưa chắc chắn / cần giữ nhịp** cho *{subject}* — xu hướng nghiêng về **Có tín hiệu tích cực** nếu chuẩn bị đủ."
                if orientation == "Xuôi"
                else f"**Chưa nên kỳ vọng quá cao** cho *{subject}* — dễ gặp trắc trở hoặc lệch kỳ vọng."
            )
            return (
                f"{ans} ({card_title} - {orientation}: {meaning_clean}).\n"
                f"{why_line}\n"
                f"Hành động: kiểm tra lại yếu tố then chốt nhất trước khi đặt niềm tin."
            )

        if q_type == "should_do":
            ans = (
                f"**Nên làm**, nhưng theo từng bước nhỏ cho *{subject}*."
                if orientation == "Xuôi"
                else f"**Chưa nên chốt vội** với *{subject}* lúc này."
            )
            return (
                f"{ans} ({card_title} - {orientation}: {meaning_clean}).\n"
                f"{why_line}\n"
                f"Hành động: lập 1 tiêu chí dừng/chốt rõ ràng trước khi quyết định."
            )

        if q_type == "who_winner":
            ans = (
                f"Không thể gọi tên chính xác một cái tên cho *{subject}*, nhưng lá bài nghiêng về "
                f"**bên giữ được phong độ ổn định và ít mắc lỗi nhất** (nếu ngược thì là **bên dễ tự làm khó mình/bị tâm lý**)."
            )
            return (
                f"{ans} ({card_title} - {orientation}: {meaning_clean}).\n"
                f"{why_line}\n"
                f"Hành động: so sánh sự ổn định, lịch thi đấu và khả năng xử lý tình huống của các bên."
            )

        if q_type == "when":
            ans = (
                f"Chưa có mốc ngày cố định cho *{subject}*; thời điểm đẹp nhất là **khi mọi điều kiện đã rõ ràng, bớt tranh cãi**."
                if orientation == "Xuôi"
                else f"Chưa phải lúc chín muồi cho *{subject}* — khả năng cao còn bị dời hoặc cần chỉnh lại."
            )
            return (
                f"{ans} ({card_title} - {orientation}: {meaning_clean}).\n"
                f"{why_line}\n"
                f"Hành động: theo dõi thêm 1–2 tín hiệu thực tế rồi mới ấn định lịch."
            )

        return (
            f"Trả lời thẳng cho *{q}*: trọng tâm nằm ở **{meaning_clean}** ({card_title} - {orientation}).\n"
            f"{why_line}\n"
            f"Hành động: chọn 1 việc nhỏ nhất có thể làm ngay hôm nay để kiểm chứng."
        )

    def _get_cached(self, key: tuple[int, bool, bool, str, str]) -> str | None:
        if self._cache_ttl <= 0:
            return None
        entry = self._cache.get(key)
        if not entry:
            return None
        expires_at, value = entry
        if time.monotonic() >= expires_at:
            self._cache.pop(key, None)
            return None
        return value

    def _set_cached(self, key: tuple[int, bool, bool, str, str], value: str) -> None:
        if self._cache_ttl <= 0:
            return
        if len(self._cache) >= self._cache_max_size:
            oldest_key = next(iter(self._cache))
            self._cache.pop(oldest_key, None)
        self._cache[key] = (time.monotonic() + self._cache_ttl, value)

    async def generate_reading_text(
        self,
        card: TarotCardLike,
        is_reversed: bool,
        topic_label: str,
        question: str,
        direct_question_mode: bool = False,
    ) -> str:
        orientation = "Ngược" if is_reversed else "Xuôi"
        base_meaning = card.reversed if is_reversed else card.upright
        q_display = self.normalize_question(question)
        card_title = f"{card.vi_name} ({card.name})" if card.vi_name != card.name else card.name

        cache_key = (
            card.index,
            is_reversed,
            direct_question_mode,
            topic_label,
            q_display.lower(),
        )
        cached = self._get_cached(cache_key)
        if cached is not None:
            return cached

        if self.gemini_client is not None and q_display:
            prompt = (
                "Bạn là người giải Tarot thẳng thắn, thực tế, không lan man.\n"
                f"Chế độ: {'Trả lời trực tiếp câu hỏi' if direct_question_mode else f'Chủ đề {topic_label}'}\n"
                f"Câu hỏi: {q_display}\n"
                f"Lá bài: {card_title} ({orientation})\n"
                f"Ý nghĩa gốc: {base_meaning}\n\n"
                "Yêu cầu:\n"
                "1. Câu đầu tiên trả lời thẳng vào câu hỏi (Có / Chưa / Nên cân nhắc / Xu hướng chính).\n"
                "2. Nêu rõ vì sao lá bài này xuất hiện cho câu hỏi đó (liên hệ biểu tượng/chiều bài với bối cảnh).\n"
                "3. Kết thúc bằng 1 hành động cụ thể."
            )
            try:
                async with self._semaphore:
                    resp = await asyncio.wait_for(
                        self.gemini_client.aio.models.generate_content(
                            model=self.model,
                            contents=prompt,
                        ),
                        timeout=self.timeout_seconds,
                    )
                text = getattr(resp, "text", None)
                if isinstance(text, str) and text.strip():
                    result = text.strip()
                    self._set_cached(cache_key, result)
                    return result
            except Exception as exc:
                print(f"Gemini fallback ({type(exc).__name__}): {exc}")

        return self.build_smart_fallback(
            card_title=card_title,
            orientation=orientation,
            base_meaning=base_meaning,
            topic_label=topic_label,
            question=q_display,
            direct_question_mode=direct_question_mode,
        )
