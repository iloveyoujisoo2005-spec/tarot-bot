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
