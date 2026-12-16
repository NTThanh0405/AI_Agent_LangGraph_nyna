from app.agent.tools.ads_tools import ads_performance
from app.agent.tools.analysis_tools import analyze_trend, compare_periods, explain_change
from app.agent.tools.api_tools import (
    HTTP_API_TOOLS, SHEET_API_TOOLS, call_business_api, list_business_apis, read_google_sheet,
)
from app.agent.tools.context_tools import get_business_knowledge, get_business_targets, get_period_events
from app.agent.tools.explore_tools import describe_table, get_sample_rows, list_tables
from app.agent.tools.nvl_tools import nvl_report
from app.agent.tools.period_tools import get_date_range
from app.agent.tools.snapshot_tools import business_snapshot
from app.agent.tools.sql_tools import run_select_query

# Tool phân tích dùng SQL viết sẵn trong app/agent/queries/ (cùng định nghĩa với báo cáo sáng) và tool tri thức.
# Tool đọc database đều kiểm tra quyền của người hỏi (ensure_access_user); tool tri thức không chạm database.
# nvl_report: số liệu kho NVL (schema nvl) từ app/agent/queries/nvl_*.sql.
ANALYSIS_TOOLS = [business_snapshot, compare_periods, analyze_trend, explain_change, nvl_report]
CONTEXT_TOOLS = [get_date_range, get_period_events, get_business_targets, get_business_knowledge]
# Khối source=api (config/scopes.yaml): endpoint HTTP và Google Sheet. graph.py chỉ gắn tool của loại khối đang có.
# ads_performance: chi phí & hiệu quả Meta Ads từ các tab báo cáo Adsplus (config/ads_report.yaml).
API_TOOLS = [list_business_apis, call_business_api, read_google_sheet, ads_performance]

# Dashboard KHÔNG còn là tool của LLM: node `dashboard` (app/agent/nodes/dashboard.py) dựng bằng code từ trang
# có sẵn (dashboard_tools.build_preset_dashboard). Tool create_dashboard vẫn nằm trong dashboard_tools.py nhưng
# không gắn cho agent nào.
ALL_TOOLS = [
    list_tables, describe_table, get_sample_rows, run_select_query,
    *ANALYSIS_TOOLS, *CONTEXT_TOOLS, *API_TOOLS,
]

# Tool theo từng agent. graph.py còn lọc thêm theo tên tool nếu build_graph(tools=...) được truyền vào.
TOOLS_BY_AGENT = {
    "coder": [list_tables, describe_table, get_sample_rows, run_select_query, *ANALYSIS_TOOLS, *CONTEXT_TOOLS,
              *API_TOOLS],
}
# Tên các tool của khối source=api. graph.py bỏ những tool mà config/scopes.yaml chưa có khối loại tương ứng
# (api_tools.unused_api_tools): không có khối HTTP thì bỏ list_business_apis/call_business_api, không có khối
# Google Sheet thì bỏ read_google_sheet.
API_TOOL_NAMES: set[str] = HTTP_API_TOOLS | SHEET_API_TOOLS
