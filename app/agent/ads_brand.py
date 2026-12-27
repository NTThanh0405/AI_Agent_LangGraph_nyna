# app/agent/ads_brand.py
# Nhãn quảng cáo: ads coffee / ads ucav / ads mupi. Mỗi nhãn một nguồn số liệu và một dashboard riêng, nên người hỏi
# phải NÓI RÕ nhãn; chưa rõ thì hỏi lại, không tự chọn. Nhận diện bằng code (không qua LLM), hàm thuần để test được.
#   - Câu có chữ "ads / quảng cáo" mà không nêu nhãn -> hỏi lại, kể cả khi lượt trước đang nói về một nhãn.
#   - Câu nối tiếp không nhắc "ads" ("còn hôm qua thì sao?") -> dùng nhãn của tin nhắn gần nhất nêu đúng một nhãn.
#   - Chỉ gõ "ads ucav": hỏi cần dashboard hay số liệu.

import re
import unicodedata
from typing import Iterable, Optional

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage

BRANDS = ("coffee", "ucav", "mupi")
BRAND_LABELS = {"coffee": "ads coffee", "ucav": "ads ucav", "mupi": "ads mupi"}
ASK_BRAND = "Bạn muốn xem của bên nào: ads coffee, ads ucav hay ads mupi? (có thể trả lời \"cả ba\")"
_ASK_KIND = "Bạn cần dashboard hay số liệu của {brand}?"

_PATTERNS = {
    "coffee": re.compile(r"\b(coffee|cafe|ca phe)\b"),
    "ucav": re.compile(r"\b(ucav|uc apartment|unique (and )?creative)\b"),
    "mupi": re.compile(r"\bmupi ?(land)?\b"),
}
_ALL = re.compile(r"\bca (ba|3)\b|\btat ca\b")
_CUE = re.compile(r"\b(ads|quang cao)\b")
_BARE = re.compile(
    r"^(cho (minh|toi|em) )?(xem )?(ads|quang cao) (coffee|cafe|ca phe|ucav|mupi ?(land)?)"
    r"( (hom (nay|qua)|(tuan|thang) (nay|truoc)))?( di| nhe)?$")


def normalize(text: str) -> str:
    t = unicodedata.normalize("NFD", (text or "").lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn").replace("đ", "d")
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", t)).strip()


def detect_brands(text: str) -> list[str]:
    t = normalize(text)
    return [b for b in BRANDS if _PATTERNS[b].search(t)]


def has_ads_cue(text: str) -> bool:
    return bool(_CUE.search(normalize(text)))


def _text(m: BaseMessage) -> str:
    c = m.content
    if isinstance(c, str):
        return c
    return " ".join(p.get("text", "") for p in c if isinstance(p, dict)) if isinstance(c, list) else ""


def _talk(messages: Iterable[BaseMessage]) -> list[BaseMessage]:
    return [m for m in messages if isinstance(m, (HumanMessage, AIMessage)) and _text(m).strip()]


def resolve_brands(question: str, messages: Iterable[BaseMessage] = ()) -> list[str]:
    """Nhãn người hỏi muốn xem; rỗng = chưa rõ, phải hỏi lại. `messages` gồm cả câu hỏi hiện tại ở cuối."""
    found = detect_brands(question)
    if found:
        return found
    before = _talk(messages)[:-1]
    asked = bool(before) and isinstance(before[-1], AIMessage) and ASK_BRAND in _text(before[-1])
    if _ALL.search(normalize(question)) and (asked or has_ads_cue(question)):
        return list(BRANDS)
    if asked or has_ads_cue(question):
        return []
    for m in reversed(before):
        found = detect_brands(_text(m))
        if len(found) == 1:
            return found
    return []


def ask_kind(question: str) -> Optional[str]:
    """Chỉ gõ "ads ucav [tuần này]": câu hỏi lại cần dashboard hay số liệu; câu đã rõ -> None."""
    if not _BARE.match(normalize(question)):
        return None
    return _ASK_KIND.format(brand=BRAND_LABELS[detect_brands(question)[0]])


def merge_reply(messages: Iterable[BaseMessage]) -> Optional[str]:
    """Tin hiện tại trả lời câu hỏi lại về nhãn / loại: ghép với câu gốc ("dashboard ads tháng này" + "ucav"
    -> "dashboard ads ucav tháng này"). Không phải lượt trả lời hỏi lại -> None."""
    talk = _talk(messages)
    if len(talk) < 3 or not isinstance(talk[-2], AIMessage) or not isinstance(talk[-3], HumanMessage):
        return None
    reply, asked, original = _text(talk[-1]), _text(talk[-2]), _text(talk[-3])
    if len(normalize(reply).split()) > 8:       # câu mới, không phải câu trả lời ngắn
        return None
    if ASK_BRAND in asked:
        brands = resolve_brands(reply, talk)
        if not brands:
            return None
        names = " và ".join(brands)
        return re.sub(r"(?i)\b(ads|quảng cáo)\b", lambda m: f"{m.group(0)} {names}", original, count=1) \
            if has_ads_cue(original) else f"{original} ads {names}"
    if any(asked.strip() == _ASK_KIND.format(brand=b) for b in BRAND_LABELS.values()) \
            and "dashboard" in normalize(reply):
        rest = re.split(r"(?i)dashboard", reply, maxsplit=1)[1].strip()   # "dashboard tháng trước" -> giữ kỳ
        return f"dashboard {original} {rest}".strip()
    return None
