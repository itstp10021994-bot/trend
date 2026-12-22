"""Chuẩn hoá tiếng Việt và gán chủ đề theo từ khoá trong tiêu đề."""
import re
import unicodedata


def norm(s):
    s = unicodedata.normalize("NFC", s or "").lower()
    return re.sub(r"\s+", " ", s.replace("–", "-")).strip()


def is_vietnamese(s):
    """Có chữ cái chỉ tiếng Việt mới dùng. Google News đôi khi trả bản dịch ngoại ngữ của báo Việt."""
    return bool(re.search(r"[ăđơư\u1ea0-\u1ef9]", norm(s)))


def title_key(title):
    """Khoá chống trùng: cùng một tiêu đề từ hai kênh chỉ tính một lần."""
    return re.sub(r"[\W_]+", " ", norm(title)).strip()


class Classifier:
    def __init__(self, config):
        self.topics = [(t["id"], [(k, self._rx(k)) for k in t["keywords"]]) for t in config["topics"]]
        self.context = [self._rx(k) for k in config["edu_context"]]
        self.ambiguous = {norm(k) for k in config["needs_edu_context"]}

    @staticmethod
    def _rx(keyword):
        # Ranh giới từ, để "ai" không khớp trong "hai" và "stem" không khớp "system".
        return re.compile(r"(?<!\w)" + re.escape(norm(keyword)) + r"(?!\w)")

    def is_education(self, text):
        return bool(self.match(text)[0]) or any(r.search(norm(text)) for r in self.context)

    def match(self, text):
        """Trả về (danh sách chủ đề, danh sách từ khoá) xuất hiện trong text."""
        n = norm(text)
        has_context = any(r.search(n) for r in self.context)
        topics, keywords = [], []
        for tid, rules in self.topics:
            hits = [k for k, r in rules if r.search(n) and (has_context or norm(k) not in self.ambiguous)]
            if hits:
                topics.append(tid)
                keywords += hits
        return topics, keywords
