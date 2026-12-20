import asyncio
import re
from typing import Any, Protocol, runtime_checkable

try:
    from google.genai import types as genai_types
except Exception:  # pragma: no cover
    genai_types = None


@runtime_checkable
class TarotCardLike(Protocol):
    index: int
    name: str
    vi_name: str
    upright: str
    reversed: str


PERSONA_SYSTEM_INSTRUCTION = (
    "Bạn là người chơi Tarot đọc bài cho bạn bè: thẳng thắn, tự nhiên, có duyên, "
    "không dùng văn chữa lành sáo rỗng hay khuôn mẫu giáo khoa.\n"
    "- Câu hỏi đố mẹo, sự thật khách quan, tin tức, công thức, tỷ số: nói thẳng Tarot không "
    "trả lời được, bẻ nhẹ theo tên/hình ảnh lá bài rồi nhắc giới hạn.\n"
    "- Câu hỏi có/không, nên/không, lựa chọn, tình cảm, công việc: chốt xu hướng ngay câu đầu, "
    "nối sát câu hỏi, nhắc 1 điểm dễ vấp.\n"
    "- Không dùng các cụm: 'Nhìn trực diện vào...', 'Lý do lá rơi vào...', 'hành động kiểm chứng'.\n"
    "- Viết tiếng Việt gọn 2–4 câu."
)

TRIVIA_RE = re.compile(
    r"\b(ai là|ông nào|bà nào|nước nào|thủ đô|mấy giờ|bao nhiêu độ|"
    r"đặt chân lên|chứng minh|công thức|tỷ số)\b",
    re.IGNORECASE,
)
DECISION_RE = re.compile(
    r"\b(có nên|nên|được không|ổn không|may mắn|thành công|đỗ|qua)\b",
    re.IGNORECASE,
)
CHOICE_RE = re.compile(
    r"\b(hay|hoặc)\b.*\b(chọn|giữa)\b|\bgiữa\b.+\bvà\b",
    re.IGNORECASE,
)


class ReadingEngine:
    def __init__(
        self,
        gemini_client: Any = None,
        model: str = "gemini-3.5-flash-lite",
        timeout_seconds: float = 20.0,
        max_concurrency: int = 4,
        cache_ttl_seconds: float = 0.0,
        cache_max_size: int = 256,
    ) -> None:
        self.gemini_client = gemini_client
        self.model = model
        self.timeout_seconds = timeout_seconds
        self._semaphore = asyncio.Semaphore(max(1, max_concurrency))
        self._cache_ttl = max(0.0, cache_ttl_seconds)
        self._cache_max_size = max(16, cache_max_size)
        self._cache: dict[tuple[int, bool, bool, str, str], str] = {}

    @staticmethod
    def normalize_question(question: str) -> str:
        return re.sub(r"\s+", " ", question or "").strip()

    @classmethod
    def is_trivia_or_factual(cls, question: str) -> bool:
        q = cls.normalize_question(question)
        return bool(q and TRIVIA_RE.search(q))

    @classmethod
    def classify_question(cls, question: str) -> str:
        q = cls.normalize_question(question)
        if not q:
            return "topic_only"
        if TRIVIA_RE.search(q):
            return "factual_or_trivia"
        if CHOICE_RE.search(q):
            return "choice"
        if DECISION_RE.search(q):
            return "yes_no_decision"
        return "open"

    @classmethod
    def build_smart_fallback(
        cls,
        card_title: str,
        card_name: str,
        orientation: str,
        base_meaning: str,
        topic_label: str,
        question: str,
        direct_question_mode: bool,
    ) -> str:
        q = cls.normalize_question(question)
        meaning = (base_meaning or "").rstrip(". ")

        if cls.is_trivia_or_factual(q):
            return (
                f"Câu này thì chịu, bài không trả lời đố mẹo hay sự thật ngoài đời được. "
                f"**{card_title} ({orientation})** chỉ hợp kiểu bẻ lái cho vui thôi."
            )

        if not q:
            return (
                f"Nhịp **{topic_label}** đang nghiêng về {meaning} "
                f"(**{card_title} - {orientation}**). Cứ giữ phần hợp với bạn nhất."
            )

        q_type = cls.classify_question(q)
        if q_type == "yes_no_decision":
            if orientation == "Xuôi":
                return f"Nghiêng về làm được, nhưng giữ nhịp vừa phải. **{card_title} (Xuôi)** thiên về {meaning}."
            return f"Chưa nên chốt vội. **{card_title} (Ngược)** báo dễ lệch nhịp hoặc thiếu dữ kiện, ngó thêm rồi hẵng quyết."

        if q_type == "choice":
            if orientation == "Xuôi":
                return f"Hợp vế nào rõ ràng, ít rườm rà hơn. **{card_title} (Xuôi)** gợi ý {meaning}."
            return f"Chưa vội chọn ngay, rà lại chỗ {meaning} trước đã."

        return f"**{card_title} ({orientation})** kéo chú ý về {meaning}; đối chiếu với thực tế của bạn rồi hãy tin."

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

        cache_key = (card.index, is_reversed, direct_question_mode, topic_label, q_display.lower())
        if self._cache_ttl > 0 and cache_key in self._cache:
            return self._cache[cache_key]

        if self.gemini_client is not None:
            q_type = self.classify_question(q_display)
            lines = [
                f'Câu hỏi: "{q_display}"' if q_display else "Không có câu hỏi riêng.",
                f"Ngữ cảnh: {'Hỏi trực tiếp' if direct_question_mode else f'Chủ đề {topic_label}'} ({q_type})",
                f"Lá bài: {card_title} — {orientation}",
                f"Gợi ý nghĩa: {base_meaning}",
            ]
            prompt = "\n".join(lines)

            config = None
            if genai_types is not None:
                config = genai_types.GenerateContentConfig(
                    system_instruction=PERSONA_SYSTEM_INSTRUCTION,
                    temperature=0.75,
                    max_output_tokens=220,
                )

            try:
                async with self._semaphore:
                    kwargs: dict[str, Any] = {"model": self.model, "contents": prompt}
                    if config is not None:
                        kwargs["config"] = config
                    resp = await asyncio.wait_for(
                        self.gemini_client.aio.models.generate_content(**kwargs),
                        timeout=self.timeout_seconds,
                    )
                text = (getattr(resp, "text", None) or "").strip()
                if text:
                    if self._cache_ttl > 0:
                        if len(self._cache) >= self._cache_max_size:
                            self._cache.pop(next(iter(self._cache)))
                        self._cache[cache_key] = text
                    return text
                print("Gemini fallback (EmptyResponse): resp.text trống.", flush=True)
            except Exception as exc:
                print(f"Gemini fallback ({type(exc).__name__}): {exc!r}", flush=True)

        return self.build_smart_fallback(
            card_title=card_title,
            card_name=card.name,
            orientation=orientation,
            base_meaning=base_meaning,
            topic_label=topic_label,
            question=q_display,
            direct_question_mode=direct_question_mode,
        )
