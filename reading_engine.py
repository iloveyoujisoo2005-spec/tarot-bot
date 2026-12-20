from __future__ import annotations

import asyncio
import hashlib
import json
import re
import time
from pathlib import Path
from typing import Any, Protocol, runtime_checkable


class WordDictionary:
    """Từ điển nối từ có lưu đĩa (JSON) để các ván sau luôn nhận từ đã thêm."""

    def __init__(
        self,
        storage_path: str | Path = "custom_words.json",
        base_words: set[str] | list[str] | tuple[str, ...] | None = None,
    ) -> None:
        self.storage_path = Path(storage_path)
        self._lock = asyncio.Lock()
        self.base_words: set[str] = {self.normalize_word(w) for w in (base_words or ())}
        self.custom_words: set[str] = set()
        self._load()

    @staticmethod
    def normalize_word(word: str) -> str:
        # Chuẩn hóa chữ thường, gộp khoảng trắng (hỗ trợ cả từ đơn và từ ghép tiếng Việt)
        cleaned = re.sub(r"\s+", " ", (word or "").strip().lower())
        return cleaned.strip(".,!?;:\"'()[]{}")

    def _load(self) -> None:
        if not self.storage_path.exists():
            self._save_unlocked()
            return
        try:
            raw = json.loads(self.storage_path.read_text(encoding="utf-8"))
            words = raw.get("words", []) if isinstance(raw, dict) else raw
            if isinstance(words, list):
                self.custom_words = {
                    self.normalize_word(w) for w in words if self.normalize_word(str(w))
                }
        except Exception as exc:
            print(f"[WordDictionary] Lỗi đọc {self.storage_path}: {exc!r}")
            self.custom_words = set()

    def _save_unlocked(self) -> None:
        self.storage_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.storage_path.with_suffix(self.storage_path.suffix + ".tmp")
        payload = {"words": sorted(self.custom_words)}
        tmp_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        tmp_path.replace(self.storage_path)

    def contains(self, word: str) -> bool:
        w = self.normalize_word(word)
        return bool(w) and (w in self.base_words or w in self.custom_words)

    async def add_word(self, word: str) -> tuple[bool, str]:
        w = self.normalize_word(word)
        if not w:
            return False, "Bạn cần nhập từ sau lệnh `!them` (ví dụ: `!them hoa mai`)."
        if len(w) > 64:
            return False, "Từ quá dài, không hợp lệ."

        async with self._lock:
            if w in self.base_words:
                return False, f"Từ **{w}** đã có sẵn trong từ điển gốc."
            if w in self.custom_words:
                return False, f"Từ **{w}** đã được thêm trước đó rồi."
            self.custom_words.add(w)
            self._save_unlocked()

        return True, f"Đã thêm **{w}** vào từ điển. Các ván sau sẽ hợp lệ từ này."


async def handle_message_command(
    content: str,
    dictionary: WordDictionary,
    *,
    current_word: str | None = None,
    used_in_match: set[str] | None = None,
) -> str | None:
    """
    Ví dụ xử lý lệnh chat:
    - `!them <từ>` -> thêm vào từ điển và lưu file ngay.
    - Kiểm tra nối từ ở ván hiện tại / ván sau: dùng `dictionary.contains(word)`.
    """
    text = (content or "").strip()
    m = re.match(r"^!them(?:\s+(.+))?$", text, flags=re.IGNORECASE)
    if not m:
        return None

    _, msg = await dictionary.add_word(m.group(1) or "")
    return msg


def is_valid_chain_word(
    candidate: str,
    prev_word: str | None,
    dictionary: WordDictionary,
    used_in_match: set[str] | None = None,
) -> tuple[bool, str]:
    w = dictionary.normalize_word(candidate)
    if not dictionary.contains(w):
        return False, f"Từ **{w}** không có trong từ điển (dùng `!them {w}` để bổ sung)."

    if used_in_match is not None and w in used_in_match:
        return False, f"Từ **{w}** đã dùng ở ván này rồi."

    if prev_word:
        prev_tokens = dictionary.normalize_word(prev_word).split()
        curr_tokens = w.split()
        if prev_tokens and curr_tokens and prev_tokens[-1] != curr_tokens[0]:
            return False, f"Từ **{w}** phải bắt đầu bằng **{prev_tokens[-1]}**."

    return True, "Hợp lệ."


# --- Phần ReadingEngine giữ nguyên của bạn ---

@runtime_checkable
class TarotCardLike(Protocol):
    index: int
    name: str
    vi_name: str
    upright: str
    reversed: str


CARD_ARCHETYPES: dict[str, tuple[str, str]] = {
    "fool": ("bước khởi đầu, sự liều lĩnh và tò mò", "mất phương hướng, chủ quan hoặc thiếu tính toán"),
    "magician": ("chủ động, kỹ năng và khả năng xoay chuyển", "phô trương, thao túng hoặc phân tán lực"),
    "high priestess": ("trực giác, bí mật và sự quan sát", "né tránh sự thật, đa nghi hoặc thiếu kết nối"),
    "empress": ("nuôi dưỡng, độ chín và sức hút", "quá tải, nuông chiều hoặc trì trệ"),
    "emperor": ("kỷ luật, cấu trúc và quyền kiểm soát", "cứng nhắc, áp đặt hoặc mất trật tự"),
    "hierophant": ("luật chơi, truyền thống và chuẩn mực", "lối mòn, giáo điều hoặc lệch chuẩn"),
    "lovers": ("sự lựa chọn, đồng điệu và cam kết", "do dự, lệch pha hoặc chia đôi lòng"),
    "chariot": ("tốc độ, ý chí thắng và điều khiển hướng đi", "mất lái, giằng co nội tâm hoặc đốt giai đoạn"),
    "strength": ("nội lực, sự bền bỉ và mềm nắn rắn buông", "kiệt sức, nóng vội hoặc tự nghi ngờ"),
    "hermit": ("chiêm nghiệm, tách lớp và tìm đáp án bên trong", "cô lập, khép kín hoặc chậm nhịp"),
    "wheel of fortune": ("chu kỳ, vận đổi và bước ngoặt", "đứng bánh, ngược nhịp hoặc lặp lại vết xe cũ"),
    "justice": ("cán cân, luật lệ và nhân–quả", "thiên vị, né trách nhiệm hoặc lệch chuẩn"),
    "hanged man": ("đổi góc nhìn, tạm dừng và chấp nhận", "mắc kẹt, chần chừ hoặc hy sinh vô ích"),
    "death": ("kết thúc, cắt đứt và tái sinh", "níu kéo, sợ đổi thay hoặc chuyển giao dang dở"),
    "temperance": ("dung hòa, nhịp đều và điều tiết", "cực đoan, thiếu kiên nhẫn hoặc mất cân bằng"),
    "devil": ("cám dỗ, ràng buộc và chấp niệm", "bị cuốn theo, lệ thuộc hoặc vỡ kỷ luật"),
    "tower": ("biến cố bất ngờ, sụp đổ và vỡ ảo tưởng", "trì hoãn cú sốc, rạn ngầm hoặc phòng thủ"),
    "star": ("hy vọng, định hướng và hồi phục", "mất niềm tin, xa rời thực tế hoặc cạn hứng"),
    "moon": ("mơ hồ, ảo ảnh và cảm xúc ngầm", "hoang mang, hiểu lầm hoặc thiếu sáng tỏ"),
    "sun": ("rõ ràng, thắng thế và năng lượng tích cực", "tự mãn, chói quá hóa mờ hoặc chậm sáng"),
    "judgement": ("tổng kết, thức tỉnh và phán quyết cuối", "bỏ lỡ tín hiệu, tự phán xét hoặc chưa sẵn sàng"),
    "world": ("hoàn tất, chu trình khép và thành tựu", "chưa khép sổ, thiếu mảnh ghép hoặc chững lại"),
}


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

    @staticmethod
    def _pick_variant(variants: list[str], seed_text: str) -> str:
        digest = hashlib.md5(seed_text.encode("utf-8")).hexdigest()
        idx = int(digest[:8], 16) % len(variants)
        return variants[idx]

    @classmethod
    def extract_subject(cls, question: str) -> str:
        q = cls.normalize_question(question).rstrip("?!.")
        q_low = q.lower()

        m_winner = re.match(r"^(?:ai sẽ|đội nào|bên nào|người nào)\s+(?:sẽ\s+|là\s+)?(.+)$", q_low)
        if m_winner:
            return m_winner.group(1).strip()

        m_luck = re.match(
            r"^(?:ngày mai|hôm nay|tuần này|tháng này)?\s*(?:của\s+(?:tôi|mình))?\s*(?:có\s+)?(may mắn|thuận lợi|ổn)\s*(?:không)?$",
            q_low,
        )
        if m_luck:
            prefix = q_low.split("có")[0].strip()
            return f"{prefix} ({m_luck.group(1)})" if prefix else m_luck.group(1)

        m_should = re.match(r"^(?:mình|tôi|bạn)?\s*(?:có\s+nên|nên)\s+(.+?)(?:\s+không)?$", q_low)
        if m_should:
            return m_should.group(1).strip()

        m_when = re.match(r"^(?:khi nào|bao giờ)\s+(.+)$", q_low)
        if m_when:
            return m_when.group(1).strip()

        return q

    @staticmethod
    def classify_question(question: str) -> str:
        q_low = question.lower()
        if re.search(r"\b(?:hay|hoặc)\b.*\b(?:nên chọn|chọn|giữa)\b|\bgiữa\b.+\bvà\b", q_low):
            return "choice"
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
        if re.search(r"\b(?:có\s+nên|nên)\b.*\bkhông\b", q_low):
            return "should_do"
        if any(k in q_low for k in ("ai sẽ", "đội nào", "bên nào", "vô địch", "thắng")):
            return "who_winner"
        if any(k in q_low for k in ("khi nào", "bao giờ")):
            return "when"
        if any(k in q_low for k in ("người ấy", "crush", "ny", "người yêu", "tình cảm", "quay lại", "nhắn tin")):
            return "relationship"
        return "open"

    @classmethod
    def _card_archetype(cls, card_name: str, orientation: str) -> str:
        key = card_name.lower().strip()
        for k, (up_desc, rev_desc) in CARD_ARCHETYPES.items():
            if k in key:
                return rev_desc if orientation == "Ngược" else up_desc
        return (
            "độ lệch nhịp, lực cản hoặc góc khuất chưa lộ diện"
            if orientation == "Ngược"
            else "động lực chính, tín hiệu vận hành và hệ quả thực tế"
        )

    @classmethod
    def why_card_for_question(
        cls,
        card_title: str,
        card_name: str,
        orientation: str,
        question: str,
        topic_label: str,
        direct_question_mode: bool,
    ) -> str:
        q = cls.normalize_question(question)
        target = f'câu hỏi "{q}"' if (direct_question_mode and q) else f"chủ đề {topic_label}"
        archetype = cls._card_archetype(card_name, orientation)
        seed = f"{card_title}|{orientation}|{q}|{topic_label}"

        variants = [
            f"Vì sao lá **{card_title}** xuất hiện cho {target}: lá này soi vào **{archetype}**, đúng chỗ bạn cần nhìn thẳng thay vì đoán mò.",
            f"Lý do lá **{card_title} ({orientation})** rơi vào {target}: nó kéo trọng tâm sang **{archetype}** để cảnh báo điểm dễ lệch pha.",
            f"Góc nối với {target}: **{card_title}** đại diện cho **{archetype}**, nên nó xuất hiện như một phép thử cho cách bạn đọc tình huống.",
        ]
        return cls._pick_variant(variants, seed)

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
        subject = cls.extract_subject(q) if q else topic_label
        why_line = cls.why_card_for_question(
            card_title=card_title,
            card_name=card_name,
            orientation=orientation,
            question=q,
            topic_label=topic_label,
            direct_question_mode=direct_question_mode,
        )
        seed = f"{card_title}|{orientation}|{q}|{topic_label}"

        if not q:
            action = cls._pick_variant(
                [
                    f"Đối chiếu **{card_title}** với 1 việc lớn nhất trong 7 ngày tới.",
                    f"Ghi lại 1 tín hiệu khớp với **{card_title}** trong hôm nay để kiểm chứng.",
                ],
                seed,
            )
            return f"**Ý nghĩa ({orientation}):** {meaning_clean}.\n{why_line}\nHành động: {action}"

        q_type = cls.classify_question(q)

        if q_type == "choice":
            ans = (
                f"Giữa các phương án trong *{subject}*, nghiêng về **phương án rõ ràng, ít rủi ro ẩn và giữ được nhịp lâu dài hơn**."
                if orientation == "Xuôi"
                else f"Với *{subject}*, chưa nên vội chọn ngay vì **một phương án đang có điểm mù hoặc kỳ vọng quá đẹp**."
            )
            return (
                f"{ans} ({card_title} - {orientation}: {meaning_clean}).\n"
                f"{why_line}\n"
                "Hành động: viết ra 2 tiêu chí quan trọng nhất rồi loại phương án không đạt."
            )

        if q_type == "yes_no_luck":
            if orientation == "Xuôi":
                ans = cls._pick_variant(
                    [
                        f"Nghiêng về **có cửa sáng**, nhưng vẫn phụ thuộc cách giữ nhịp cho *{subject}*.",
                        f"**Khả thi ở mức vừa**, cần đúng thời điểm và đủ chuẩn bị cho *{subject}*.",
                    ],
                    seed,
                )
            else:
                ans = cls._pick_variant(
                    [
                        f"**Chưa nên đặt cược nhiều** cho *{subject}* — dễ hụt nhịp hoặc sai kỳ vọng.",
                        f"Xu hướng **chưa thuận hẳn** cho *{subject}*, nên phòng hờ phương án dự phòng.",
                    ],
                    seed,
                )
            action = cls._pick_variant(
                [
                    "Rà lại 1 điều kiện bắt buộc nhất trước khi chốt.",
                    "Giữ quy mô nhỏ ở bước đầu để giảm rủi ro.",
                ],
                seed + "|a",
            )
            return f"{ans} ({card_title} - {orientation}: {meaning_clean}).\n{why_line}\nHành động: {action}"

        if q_type == "should_do":
            if orientation == "Xuôi":
                ans = cls._pick_variant(
                    [
                        f"**Nên làm**, nhưng chia nhỏ từng chặng cho *{subject}*.",
                        f"Có thể **đi tiếp** với *{subject}*, miễn là có mốc kiểm soát rõ.",
                    ],
                    seed,
                )
            else:
                ans = cls._pick_variant(
                    [
                        f"**Nên khựng lại** một nhịp với *{subject}* trước khi ký/chốt.",
                        f"**Chưa vội chốt** *{subject}* lúc này vì còn điểm mù.",
                    ],
                    seed,
                )
            action = "Chốt 1 tiêu chí dừng hoặc 1 điều kiện đạt trước khi hành động."
            return f"{ans} ({card_title} - {orientation}: {meaning_clean}).\n{why_line}\nHành động: {action}"

        if q_type == "who_winner":
            if orientation == "Xuôi":
                ans = cls._pick_variant(
                    [
                        f"Lá bài không gọi đích danh một cái tên cho *{subject}*, nhưng nghiêng về **bên giữ nhịp và kỷ luật tốt nhất**.",
                        f"Với *{subject}*, ưu thế đang thuộc về **bên ít sai số và chuyển hóa cơ hội gọn nhất**.",
                    ],
                    seed,
                )
            else:
                ans = cls._pick_variant(
                    [
                        f"Với *{subject}*, lá bài cảnh báo **bên dễ tự làm khó mình hoặc vỡ bài vì tâm lý** sẽ hụt hơi.",
                        f"Chưa thể chốt tên cho *{subject}*, nhưng cục diện dễ đảo chiều nếu có đội **chủ quan/mất kiểm soát**.",
                    ],
                    seed,
                )
            action = "So sánh độ ổn định gần đây, khả năng thích ứng khi bị dẫn trước và lịch thi đấu."
            return f"{ans} ({card_title} - {orientation}: {meaning_clean}).\n{why_line}\nHành động: {action}"

        if q_type == "when":
            ans = (
                f"Chưa có ngày cố định cho *{subject}*; mốc đẹp nhất là khi các điều kiện đã rõ ràng."
                if orientation == "Xuôi"
                else f"Chưa phải lúc chín muồi cho *{subject}* — khả năng cao còn dời hoặc đổi kế hoạch."
            )
            return (
                f"{ans} ({card_title} - {orientation}: {meaning_clean}).\n"
                f"{why_line}\n"
                "Hành động: đợi thêm 1–2 tín hiệu xác nhận rồi mới chốt lịch."
            )

        if q_type == "relationship":
            ans = (
                f"Về *{subject}*, tín hiệu nghiêng về **cởi mở và chủ động đúng mức** để xem phản hồi thật."
                if orientation == "Xuôi"
                else f"Về *{subject}*, dễ có **lệch nhịp hoặc hiểu lầm ngầm** — đừng vội suy diễn quá xa."
            )
            return (
                f"{ans} ({card_title} - {orientation}: {meaning_clean}).\n"
                f"{why_line}\n"
                "Hành động: nói rõ 1 ý chính ngắn gọn, không vòng vo để kiểm chứng thái độ đối phương."
            )

        ans = cls._pick_variant(
            [
                f"Trả lời thẳng cho *{q}*: trọng tâm nằm ở **{meaning_clean}**.",
                f"Nhìn trực diện vào *{q}*, tín hiệu nổi bật nhất là **{meaning_clean}**.",
            ],
            seed,
        )
        return (
            f"{ans} ({card_title} - {orientation}).\n"
            f"{why_line}\n"
            "Hành động: làm 1 bước nhỏ nhất có thể kiểm chứng ngay hôm nay."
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
            prompt_focus = (
                f"Câu hỏi cụ thể: {q_display} (dạng: {q_type})"
                if q_display
                else f"Người dùng không nhập câu hỏi riêng; hãy giải theo chủ đề: {topic_label}."
            )
            prompt = (
                "Bạn là người đọc Tarot thẳng thắn, thực tế, không sáo rỗng, không lan man.\n"
                f"Chế độ: {'Trả lời trực tiếp câu hỏi' if direct_question_mode else f'Chủ đề {topic_label}'}\n"
                f"{prompt_focus}\n"
                f"Lá bài: {card_title} ({orientation})\n"
                f"Ý nghĩa gốc: {base_meaning}\n\n"
                "Quy tắc bắt buộc:\n"
                "1. Câu đầu tiên phải trả lời THẲNG vào câu hỏi (nếu là câu hỏi Có/Không hoặc Nên/Không thì nêu rõ xu hướng nghiêng về bên nào trước, kèm điều kiện).\n"
                "2. Đoạn tiếp theo giải thích ngắn gọn vì sao lá bài này xuất hiện ở chiều Xuôi/Ngược cho đúng câu hỏi đó.\n"
                "3. Kết thúc bằng đúng 1 hành động cụ thể, làm được trong 24h–7 ngày tới.\n"
                "4. Không nhắc lại nguyên văn 'Ý nghĩa gốc' một cách máy móc; viết tiếng Việt tự nhiên, gọn dưới 140 chữ."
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
