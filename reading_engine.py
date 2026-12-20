import asyncio
import hashlib
import re
import time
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
    "Bạn là người chơi Tarot đọc bài cho bạn bè: thực tế, tự nhiên, hơi có duyên, "
    "không đọc sách giáo khoa, không dùng văn chữa lành sáo rỗng.\n"
    "Quy tắc bắt buộc:\n"
    "1. Nếu câu hỏi là đố mẹo, sự thật khách quan, khoa học, tin tức hoặc ngoài phạm vi Tarot "
    "(ví dụ 'ai là người đặt chân lên mặt trời', 'tỷ số bao nhiêu'): nói thẳng bài không trả lời "
    "được chuyện đó, có thể bẻ nhẹ theo tên/hình ảnh lá bài cho vui rồi nhắc lại giới hạn.\n"
    "2. Nếu là câu hỏi có/không, nên/không, lựa chọn, tình cảm, công việc: chốt cảm nhận/xu hướng "
    "ngay câu đầu, nối vào đúng bối cảnh câu hỏi, rồi nhắc 1 điểm dễ vấp.\n"
    "3. Không lặp lại khung 'Nhìn trực diện vào...', 'Lý do lá rơi vào...', 'Hành động: làm 1 bước nhỏ kiểm chứng'.\n"
    "4. Viết tiếng Việt tự nhiên, gọn 2–4 câu (khoảng 50–110 chữ)."
)


class ReadingEngine:
    def __init__(
        self,
        gemini_client: Any = None,
        model: str = "gemini-2.5-flash",
        timeout_seconds: float = 20.0,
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

    @staticmethod
    def _pick_variant(variants: list[str], seed_text: str) -> str:
        digest = hashlib.md5(seed_text.encode("utf-8")).hexdigest()
        return variants[int(digest[:8], 16) % len(variants)]

    @staticmethod
    def is_trivia_or_factual(question: str) -> bool:
        q = (question or "").lower().strip()
        if not q:
            return False
        patterns = (
            r"\bai là\b",
            r"\bông nào\b",
            r"\bbà nào\b",
            r"\bnước nào\b",
            r"\bthủ đô\b",
            r"\bmấy giờ\b",
            r"\bbao nhiêu độ\b",
            r"\bđặt chân lên\b",
            r"\bchứng minh\b",
            r"\bcông thức\b",
            r"\btỷ số\b",
        )
        return any(re.search(p, q) for p in patterns)

    @staticmethod
    def classify_question(question: str) -> str:
        q_low = (question or "").lower()
        if ReadingEngine.is_trivia_or_factual(q_low):
            return "factual_or_trivia"
        if re.search(r"\b(hay|hoặc)\b.*\b(chọn|giữa)\b|\bgiữa\b.+\bvà\b", q_low):
            return "choice"
        if re.search(r"\b(có nên|nên|được không|ổn không|may mắn|thành công|đỗ|qua)\b", q_low):
            return "yes_no_decision"
        if re.search(r"\b(ai|đội nào|bên nào|thắng|vô địch)\b", q_low):
            return "who_winner"
        if re.search(r"\b(khi nào|bao giờ|ngày nào)\b", q_low):
            return "when"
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
        meaning_clean = (base_meaning or "").rstrip(". ")
        seed = f"{card_title}|{orientation}|{q}|{topic_label}"

        if q and cls.is_trivia_or_factual(q):
            return cls._pick_variant(
                [
                    f"Câu này thì chịu, bài không trả lời đố mẹo hay sự thật ngoài đời được. Lật ra **{card_title} ({orientation})** chỉ thấy hợp kiểu chơi chữ thôi, còn muốn hỏi thật thì đổi sang chuyện bạn đang cân nhắc.",
                    f"Hỏi mấy câu kiểu này thì Tarot bó tay thật. **{card_title} ({orientation})** không kiểm chứng được dữ kiện, chỉ hợp soi xem lúc này bạn đang tò mò hay đang đổi gió.",
                ],
                seed,
            )

        if not q:
            return (
                f"Nhịp **{topic_label}** đang nghiêng về kiểu: {meaning_clean} "
                f"(**{card_title} - {orientation}**). Cứ giữ đúng phần hợp với mình nhất rồi làm."
            )

        q_type = cls.classify_question(q)
        if q_type == "yes_no_decision":
            if orientation == "Xuôi":
                return (
                    f"Nghiêng về làm được, nhưng giữ nhịp vừa phải thôi. "
                    f"**{card_title} (Xuôi)** thiên về {meaning_clean}, đừng ôm đồm quá tay."
                )
            return (
                f"Chưa nên chốt vội. **{card_title} (Ngược)** báo dễ có chỗ lệch nhịp hoặc chưa rõ ràng, "
                f"ngó thêm một bước rồi hẵng quyết."
            )

        if q_type == "choice":
            if orientation == "Xuôi":
                return (
                    f"Hợp nghiêng về vế nào rõ ràng, ít rườm rà và giữ được lâu hơn. "
                    f"**{card_title} (Xuôi)** gợi ý {meaning_clean}."
                )
            return (
                f"Chưa vội chọn ngay vì đang có điểm mù hoặc kỳ vọng hơi lệch. "
                f"**{card_title} (Ngược)** nhắc rà lại phần {meaning_clean} trước."
            )

        return (
            f"Với chuyện này, **{card_title} ({orientation})** kéo chú ý về phía {meaning_clean}. "
            f"Đừng vội tin tuyệt đối, cứ đối chiếu với thực tế của bạn."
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

        if self.gemini_client is not None:
            q_type = self.classify_question(q_display) if q_display else "topic_only"
            prompt = (
                f"Người hỏi: \"{q_display}\"\n" if q_display else ""
            ) + (
                f"Chế độ: {'Hỏi trực tiếp' if direct_question_mode else f'Chủ đề {topic_label}'}\n"
                f"Dạng câu hỏi: {q_type}\n"
                f"Lá bài vừa lật: {card_title} ({orientation})\n"
                f"Gợi ý nghĩa lá: {base_meaning}\n\n"
                "Trả lời đúng giọng người chơi Tarot đọc cho bạn bè như đã dặn."
            )

            config = None
            if genai_types is not None:
                config = genai_types.GenerateContentConfig(
                    system_instruction=PERSONA_SYSTEM_INSTRUCTION,
                    temperature=0.7,
                    max_output_tokens=260,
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
                text = getattr(resp, "text", None)
                if isinstance(text, str) and text.strip():
                    result = text.strip()
                    self._set_cached(cache_key, result)
                    return result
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
