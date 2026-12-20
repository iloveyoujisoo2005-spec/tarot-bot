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
    def classify_question(question: str) -> str:
        q_low = question.lower()
        if re.search(r"\b(hay|hoặc)\b.*\b(chọn|giữa)\b|\bgiữa\b.+\bvà\b", q_low):
            return "choice"
        if re.search(r"\b(có nên|nên|được không|ổn không|may mắn|thành công|đỗ|qua)\b", q_low):
            return "yes_no_decision"
        if re.search(r"\b(ai|đội nào|bên nào|thắng|vô địch)\b", q_low):
            return "who_winner"
        if re.search(r"\b(khi nào|bao giờ|mấy giờ|ngày nào)\b", q_low):
            return "when"
        if re.search(r"\b(tại sao|vì sao|sao lại)\b", q_low):
            return "why"
        if re.search(r"\b(làm sao|cách nào|thế nào)\b", q_low):
            return "how"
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
        meaning_clean = base_meaning.rstrip(". ")
        seed = f"{card_title}|{orientation}|{q}|{topic_label}"

        if not q:
            return (
                f"Chủ đề **{topic_label}** nghiêng về: {meaning_clean} ({card_title} - {orientation}).\n"
                "Gợi ý: chọn 1 việc quan trọng nhất hôm nay để áp dụng."
            )

        q_type = cls.classify_question(q)
        if q_type == "yes_no_decision":
            verdict = (
                "Nghiêng về **Nên / Có thể làm**, nhưng giữ mức vừa phải."
                if orientation == "Xuôi"
                else "Nghiêng về **Chưa nên vội / Cân nhắc thêm** vì dễ lệch nhịp."
            )
            return f"{verdict}\nVì **{card_title} ({orientation})** gợi ý: {meaning_clean}."

        if q_type == "choice":
            verdict = (
                "Nghiêng về lựa chọn **rõ ràng, ít rủi ro ẩn và giữ nhịp ổn định hơn**."
                if orientation == "Xuôi"
                else "Chưa nên chốt vội vì một vế đang có **điểm mù hoặc kỳ vọng lệch**."
            )
            return f"{verdict}\nGóc nhìn từ **{card_title} ({orientation})**: {meaning_clean}."

        return (
            f"Trả lời cho *{q}*: **{card_title} ({orientation})** nhấn mạnh **{meaning_clean}**.\n"
            "Lưu ý: đối chiếu thẳng với hoàn cảnh thực tế trước khi quyết định."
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
            context_line = (
                f"Câu hỏi của người dùng: \"{q_display}\" (loại: {q_type})"
                if q_display
                else f"Không có câu hỏi riêng; chủ đề: {topic_label}."
            )
            prompt = (
                f"{context_line}\n"
                f"Lá bài: {card_title} ({orientation})\n"
                f"Từ khóa tham chiếu: {base_meaning}\n\n"
                "Hãy trả lời ĐÚNG trọng tâm câu hỏi trên:\n"
                "- Dòng 1: Chốt thẳng câu trả lời (Nên/Không nên, Có/Không, chọn hướng nào, hoặc đáp án trực tiếp cho câu hỏi mở).\n"
                "- Dòng 2-3: Giải thích ngắn gọn vì sao lá bài ở chiều này phù hợp với tình huống.\n"
                "- Dòng cuối: 1 gợi ý thực tế, ngắn gọn.\n"
                "- Cấm dùng khuôn sáo ('Nhìn trực diện vào...', 'Lý do lá rơi vào...', 'bước nhỏ kiểm chứng'). Tối đa ~110 chữ."
            )

            config = None
            if genai_types is not None:
                config = genai_types.GenerateContentConfig(
                    system_instruction=(
                        "Bạn là Tarot reader thực tế, trả lời thẳng vào câu hỏi của người dùng "
                        "bằng tiếng Việt tự nhiên, không lan man, không lặp lại khuôn mẫu."
                    ),
                    temperature=0.55,
                    max_output_tokens=300,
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
                print("Gemini fallback (EmptyResponse): resp.text trống.")
            except Exception as exc:
                print(f"Gemini fallback ({type(exc).__name__}): {exc!r}")

        return self.build_smart_fallback(
            card_title=card_title,
            card_name=card.name,
            orientation=orientation,
            base_meaning=base_meaning,
            topic_label=topic_label,
            question=q_display,
            direct_question_mode=direct_question_mode,
        )
