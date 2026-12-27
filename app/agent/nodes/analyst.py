# app/agent/nodes/analyst.py
# Analyst: hiểu câu hỏi -> AnalysisBrief (không truy vấn, không trả lời người dùng).
# Cụm thời gian do LLM chép lại (period_text) rồi được đổi thành ngày bằng periods.resolve_period,
# nên khoảng ngày luôn giống đường tắt báo cáo và các lệnh /tuan /thang (LLM không tự tính ngày).

import logging
import re
from typing import Optional

from langchain_core.exceptions import OutputParserException
from langchain_core.runnables import RunnableConfig

from app.agent import ads_brand, knowledge
from app.agent.contracts import ADS_PAGE, AnalysisBrief
from app.agent.nodes import _common as C
from app.agent.periods import PeriodError, resolve_period
from app.agent.tools import ads_match

logger = logging.getLogger(__name__)


class AnalystOutput(AnalysisBrief):
    """Cái LLM điền: AnalysisBrief + cụm thời gian nguyên văn."""

    period_text: Optional[str] = None


def build_brief(out: Optional[AnalystOutput], question: str) -> AnalysisBrief:
    q = (question or "").strip()[:2000] or "(trống)"
    if out is None:
        return AnalysisBrief(question=q, intent="lookup")
    data = out.model_dump()
    period_text = data.pop("period_text", None)
    data["question"] = q  # luôn giữ nguyên câu hỏi gốc
    data["preferred_query"] = None
    if period_text and period_text.strip():
        try:
            p = resolve_period(period_text)
            data["period_start"], data["period_end"] = p.start, p.end
        except PeriodError:
            logger.info("Analyst: không đổi được cụm thời gian %r, giữ ngày LLM đưa (nếu có)", period_text)
    if (data.get("period_start") is None) != (data.get("period_end") is None):
        data["period_start"] = data["period_end"] = None
    try:
        return AnalysisBrief(**data)
    except ValueError:
        return AnalysisBrief(question=q, intent=data.get("intent") or "lookup")


# Khối dữ liệu -> (tên mảng khi hỏi lại, cách câu hỏi lại hay nhắc tới mảng đó)
AREAS = {
    "coffee": ("bán hàng (coffee)", re.compile(r"bán hàng|\(coffee\)")),
    "nvl": ("kho nguyên vật liệu (NVL)", re.compile(r"\bnvl\b|nguyên (vật )?liệu|\bkho\b")),
    "ads": ("quảng cáo (ads)", re.compile(r"\bads\b|quảng cáo")),
}


def limit_clarify(brief: AnalysisBrief, scopes) -> AnalysisBrief:
    """Câu hỏi lại không được nhắc tới mảng người hỏi không có quyền (không chỉ dựa vào lời dặn trong prompt).
    Nhắc tới -> viết lại chỉ với các mảng được xem; còn một mảng thì không hỏi nữa. scopes None = không rõ, giữ nguyên."""
    question = (brief.clarify_question or "").lower()
    if not question or scopes is None:
        return brief
    if not any(area.search(question) for key, (_, area) in AREAS.items() if key not in scopes):
        return brief
    names = [name for key, (name, _) in AREAS.items() if key in scopes]
    asked = f"Bạn muốn xem ở mảng nào: {', '.join(names[:-1])} hay {names[-1]}?" if len(names) > 1 else None
    return brief.model_copy(update={"clarify_question": asked})


def as_campaign_brief(brief: AnalysisBrief, names: list[str]) -> AnalysisBrief:
    """Câu hỏi nhắc đúng tên chiến dịch ads: lấy số bằng ads_performance, không tra món / nhóm món."""
    listed = "; ".join(names)
    return brief.model_copy(update={
        "intent": brief.intent if brief.intent in ("compare", "trend") else "lookup",
        "ready_tool": "ads_performance",
        "filters": {"chiến dịch": listed},
        "metrics": [],
        "dimensions": [],
        "needs_chart": False,
        "needs_dashboard": False,
        "dashboard_pages": [],
        "clarify_question": None,
        "notes": f"'{listed}' là chiến dịch quảng cáo trong sheet báo cáo ads, KHÔNG phải món bán. "
                 f"Gọi ads_performance với campaign='{names[0]}'.",
    })


def apply_ads_brand(brief: AnalysisBrief, question: str, brands: list[str], scopes) -> AnalysisBrief:
    """Câu hỏi về quảng cáo phải rõ nhãn (coffee / ucav / mupi): rõ thì ghi vào brief, chưa rõ thì hỏi lại."""
    if brief.intent == "dashboard" and ADS_PAGE not in brief.dashboard_pages and set(brands) & {"ucav", "mupi"} \
            and ads_brand.detect_brands(question):       # "dashboard ucav": hai nhãn này chỉ có dashboard ads
        brief = brief.model_copy(update={"dashboard_pages": [ADS_PAGE]})
    is_plan = brief.ready_tool == "read_google_sheet" and ads_brand.has_ads_cue(question)
    if not (brief.ready_tool == "ads_performance" or ADS_PAGE in brief.dashboard_pages or is_plan):
        return brief
    if is_plan and not brands:      # sheet kế hoạch chỉ có của coffee: không có gì để chọn, khỏi hỏi lại
        note = "Kế hoạch quảng cáo này là của ads coffee; nói rõ điều đó trong câu trả lời."
        return brief.model_copy(update={"notes": f"{note} {brief.notes}".strip()[:1000]})
    if not brands:
        if scopes is not None and "ads" not in scopes:   # không có quyền: để tool / node báo
            return brief
        return brief.model_copy(update={"clarify_question": brief.clarify_question or ads_brand.ASK_BRAND})
    note = f"Nhãn quảng cáo: {', '.join(brands)}. Gọi ads_performance riêng cho từng nhãn (brand=...)."
    update = {"ads_brands": brands}
    if is_plan and brands != ["coffee"]:
        note += " Sheet kế hoạch quảng cáo chỉ có của coffee; ucav và mupi chỉ có số liệu đã chạy."
        update["ready_tool"] = "ads_performance"
    return brief.model_copy(update={**update, "notes": f"{note} {brief.notes}".strip()[:1000]})


async def analyst_node(state: dict, config: RunnableConfig) -> dict:
    question = C.last_human_text(state["messages"])
    system = C.system_message("analyst", config, [knowledge.business_context(), knowledge.glossary()])
    llm = C.get_llm("analyst").with_structured_output(AnalystOutput)
    out = None
    try:
        out = await llm.ainvoke([system, *C.plain_history(state["messages"])])
    except (OutputParserException, ValueError) as e:  # lỗi định dạng đầu ra -> làm tiếp với brief tối thiểu
        logger.warning("Analyst trả dữ liệu sai dạng, dùng brief tối thiểu: %s", e)
    if out is not None and not isinstance(out, AnalystOutput):
        out = None
    cfgv = config.get("configurable") or {}
    scopes = cfgv.get("user_scopes")
    brief = limit_clarify(build_brief(out, question), scopes)
    brands = ads_brand.resolve_brands(question, state["messages"])
    if brief.intent != "dashboard":
        names, ask, found_in = await ads_match.detect_campaigns(
            question, user_id=cfgv.get("user_id") or state.get("user_id"),
            role=cfgv.get("user_role") or state.get("user_role"), brands=ads_brand.detect_brands(question))
        if names:
            brief = as_campaign_brief(brief, names)
            if ask:  # nhiều chiến dịch khớp (hoặc tên giống món): liệt kê để người hỏi chọn
                brief = brief.model_copy(update={"clarify_question": ads_match.which_campaign(
                    names, sales=scopes is None or "coffee" in scopes)})
            if len(found_in) == 1:   # tên chiến dịch chỉ có ở một nhãn: đã rõ nhãn
                brands = found_in
    brief = apply_ads_brand(brief, question, brands, scopes)
    return {"brief": brief.model_dump(mode="json")}
