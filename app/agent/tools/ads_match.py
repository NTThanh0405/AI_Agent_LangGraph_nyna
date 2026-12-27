# app/agent/tools/ads_match.py
# Nhận ra câu hỏi đang nói về một CHIẾN DỊCH quảng cáo (tên bài trong sheet báo cáo ads), để Analyst không coi nó là
# món / nhóm món trên POS. Đối chiếu bằng code, không qua LLM: so theo từ, không phân biệt hoa thường / dấu / emoji.

import asyncio
import logging
import re
from typing import Iterable, Optional

from app.agent.ads_brand import BRANDS
from app.agent.tools.ads_data import fold
from app.agent.tools.ads_tools import load_ads_context

logger = logging.getLogger(__name__)

# Người hỏi nói rõ về quảng cáo ("danh mục" là cách người dùng gọi một chiến dịch trong báo cáo ads)
_ADS_CUE = re.compile(r"\b(ads|quang cao|chien dich|campaign|danh muc|cpm|cpc|ctr|tin nhan|tuong tac)\b")
# Hỏi về bán hàng / kho: tên trùng với chiến dịch (tên cửa hàng, tên món) thì vẫn là câu hỏi bán hàng.
# Giữ dấu để "bạn" không bị coi là "bán".
_SALES_CUE = re.compile(r"\b(doanh thu|doanh số|bán|món|sản phẩm|đơn hàng|số đơn|khách|tồn kho|nguyên liệu)\b")
MIN_WORDS_WITH_CUE = 2
MIN_WORDS_WITHOUT_CUE = 4  # không nói gì tới ads: chỉ tin tên dài, đặc trưng


# Chữ đệm của câu hỏi (đã bỏ dấu). Bỏ đi còn lại "phần lõi" người hỏi muốn xem, để khớp một phần tên chiến dịch.
_FILLER = set("""cho toi minh ban xem lay gui du lieu so thong tin ke bao cao ve cua theo ngay thang nam tuan hom nay qua
truoc den tu vua roi the nao ra sao giup voi a nhe di danh muc chien dich ads quang campaign bai cai co bao nhieu hien
cuoi dau hay la thi duoc khong chi tiet""".split())
# Lõi bắt đầu bằng các chữ này dễ là món uống / đồ ăn: khớp một phần thì hỏi lại chứ không tự chọn
_FOOD = ("ca phe", "tra ", "banh ", "sua ", "nuoc ")
MAX_LISTED = 6


def words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", fold(text))


def contains(haystack: list[str], needle: list[str]) -> bool:
    n = len(needle)
    return bool(n) and any(haystack[i:i + n] == needle for i in range(len(haystack) - n + 1))


def core_words(question: str) -> list[str]:
    q = re.sub(r"\bquảng cáo\b", " ", (question or "").lower())
    return [w for w in words(q) if w not in _FILLER and not w.isdigit()]


def partial_campaigns(question: str, names: Iterable[str]) -> tuple[list[str], bool]:
    """Người hỏi gõ tắt tên ("private boardgame"). Trả (các tên chứa phần lõi, có cần hỏi lại không)."""
    core = core_words(question)
    cue = bool(_ADS_CUE.search(" ".join(words(question))))
    if len(core) < 2 or (not cue and _SALES_CUE.search((question or "").lower())):
        return [], False
    hits = [n for n in sorted(set(names)) if contains(words(n), core)]
    exact = [n for n in hits if words(n) == core]
    if exact:
        hits = exact[:1]
    if not hits:
        return [], False
    food = not cue and (" ".join(core) + " ").startswith(_FOOD)
    return hits, len(hits) > 1 or food


def may_mention_campaign(question: str) -> bool:
    """Lọc nhanh trước khi đọc sheet."""
    q = words(question)
    if _ADS_CUE.search(" ".join(q)):
        return True
    if _SALES_CUE.search((question or "").lower()):
        return False
    return len(q) >= MIN_WORDS_WITHOUT_CUE or len(core_words(question)) >= 2


def match_campaigns(question: str, names: Iterable[str]) -> list[str]:
    """Các tên chiến dịch xuất hiện nguyên cụm trong câu hỏi; tên nằm trong một tên khớp dài hơn thì bỏ."""
    q = words(question)
    cue = bool(_ADS_CUE.search(" ".join(q)))
    if not cue and _SALES_CUE.search((question or "").lower()):
        return []
    need = MIN_WORDS_WITH_CUE if cue else MIN_WORDS_WITHOUT_CUE
    found: dict[str, list[str]] = {}
    for name in sorted(set(names)):
        w = words(name)
        if len(w) >= need and contains(q, w):
            found.setdefault(name, w)
    return [n for n, w in found.items() if not any(len(o) > len(w) and contains(o, w) for o in found.values())]


async def _names(brand: str, *, user_id, role: Optional[str]) -> list[str]:
    """Tên bài của một nhãn, mới nhất trước; không có quyền / không đọc được sheet -> rỗng (không raise)."""
    try:
        ctx = await load_ads_context(user_id=user_id, role=role, with_revenue=False, brand=brand)
        return [r.post for r in sorted(ctx.data.rows, key=lambda r: r.ngay, reverse=True)]
    except Exception as e:
        logger.info("Không đối chiếu được tên chiến dịch ads %s: %s", brand, type(e).__name__)
        return []


async def detect_campaigns(question: str, *, user_id, role: Optional[str],
                           brands: Iterable[str] = ()) -> tuple[list[str], bool, list[str]]:
    """(chiến dịch được nhắc, cần hỏi lại không, các nhãn có chiến dịch đó). brands: nhãn người hỏi đã nêu; chưa nêu
    thì tìm ở mọi nhãn khi câu hỏi nói về quảng cáo, còn không chỉ tìm ở ads coffee (tên bài UCAV hay trùng tên khu
    vực của cửa hàng: "Trần Hưng Đạo", "Nguyễn Trãi")."""
    brands = list(brands)
    if not brands and not may_mention_campaign(question):
        return [], False, []
    if not brands:
        brands = list(BRANDS) if _ADS_CUE.search(" ".join(words(question))) else ["coffee"]
    by_brand = dict(zip(brands, await asyncio.gather(*(_names(b, user_id=user_id, role=role) for b in brands))))
    names = [n for b in brands for n in by_brand[b]]
    hits, ask = match_campaigns(question, names), False
    if not hits:
        hits, ask = partial_campaigns(question, names)
        hits = sorted(hits, key=names.index)
    return hits, ask, [b for b in brands if set(by_brand[b]) & set(hits)]


def which_campaign(names: list[str], *, sales: bool) -> str:
    """Câu hỏi lại kèm danh sách chiến dịch khớp; sales: người hỏi xem được bán hàng thì nhắc cả lựa chọn đó."""
    listed = "\n".join(f"- {n}" for n in names[:MAX_LISTED])
    more = f"\n(còn {len(names) - MAX_LISTED} chiến dịch khác)" if len(names) > MAX_LISTED else ""
    other = "\nNếu bạn muốn xem số bán hàng thì nói rõ giúp mình." if sales else ""
    return f"Bạn muốn xem chiến dịch quảng cáo nào?\n{listed}{more}{other}"
