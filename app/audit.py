# app/audit.py
# Nhật ký truy vết trong agent_state.audit_log: ai hỏi gì, ở phiên nào, kết quả ra sao, và các
# thay đổi quyền (auth.log_change ghi status='perm_change'). init_audit tạo/bổ sung bảng khi
# khởi động (app/main.py); log_turn ghi mỗi lượt hỏi và KHÔNG BAO GIỜ raise, để lỗi ghi nhật ký
# không làm hỏng câu trả lời. retention.py tự xoá dòng cũ hơn AUDIT_RETENTION_DAYS ngày (mặc định 180).
# Cột khớp với sql/create_list_user.sql; ALTER bên dưới bổ sung cho bảng tạo từ bản cũ.
#
# Mỗi lượt hỏi còn ghi dấu vết (app/agent/trace.py): intent, kỳ, ready_tool, các node đã chạy, tool đã gọi
# (kèm tham số), SQL tự viết, model, token (gồm token cache), số lần gọi LLM; và phản hồi 👍/👎 của người
# hỏi (set_feedback). KHÔNG lưu câu trả lời hay bảng số liệu.
# Dùng để xem câu hay gặp / tốn token / bị chấm 👎 rồi biến thành SQL viết sẵn, ví dụ:
#   SELECT question, intent, input_tokens, feedback FROM agent_state.audit_log
#   WHERE status = 'ok' ORDER BY input_tokens DESC LIMIT 50;

import json
import logging
from typing import Optional

from psycopg_pool import AsyncConnectionPool

from app.agent.trace import TurnTrace

logger = logging.getLogger(__name__)

_MAX_QUESTION_CHARS = 2000

# Mỗi phần tử là MỘT câu lệnh: pool dùng prepare_threshold=0 nên không chạy được nhiều lệnh
# trong một lần execute.
_CREATE_SQL = (
    """
    CREATE TABLE IF NOT EXISTS agent_state.audit_log (
        id            bigserial PRIMARY KEY,
        created_at    timestamptz NOT NULL DEFAULT now(),
        user_id       text,
        user_role     text,
        thread_id     text,
        question      text,
        sql_executed  text[],
        row_count     int,
        status        text,
        input_tokens  int,
        output_tokens int,
        duration_ms   int
    )
    """,
    "ALTER TABLE agent_state.audit_log ADD COLUMN IF NOT EXISTS user_role text",
    "ALTER TABLE agent_state.audit_log ADD COLUMN IF NOT EXISTS thread_id text",
    "ALTER TABLE agent_state.audit_log ADD COLUMN IF NOT EXISTS intent text",
    "ALTER TABLE agent_state.audit_log ADD COLUMN IF NOT EXISTS period_start date",
    "ALTER TABLE agent_state.audit_log ADD COLUMN IF NOT EXISTS period_end date",
    "ALTER TABLE agent_state.audit_log ADD COLUMN IF NOT EXISTS ready_tool text",
    "ALTER TABLE agent_state.audit_log ADD COLUMN IF NOT EXISTS route text[]",
    "ALTER TABLE agent_state.audit_log ADD COLUMN IF NOT EXISTS tool_calls jsonb",
    "ALTER TABLE agent_state.audit_log ADD COLUMN IF NOT EXISTS models text[]",
    "ALTER TABLE agent_state.audit_log ADD COLUMN IF NOT EXISTS llm_calls int",
    "ALTER TABLE agent_state.audit_log ADD COLUMN IF NOT EXISTS cache_read_tokens int",
    "ALTER TABLE agent_state.audit_log ADD COLUMN IF NOT EXISTS cache_write_tokens int",
    "ALTER TABLE agent_state.audit_log ADD COLUMN IF NOT EXISTS feedback smallint",   # 1 = 👍, -1 = 👎
    "ALTER TABLE agent_state.audit_log ADD COLUMN IF NOT EXISTS feedback_at timestamptz",
    "CREATE INDEX IF NOT EXISTS idx_audit_created ON agent_state.audit_log (created_at)",
    "CREATE INDEX IF NOT EXISTS idx_audit_user ON agent_state.audit_log (user_id, created_at)",
)


async def init_audit(pool: AsyncConnectionPool) -> None:
    """Tạo bảng audit_log nếu chưa có và bổ sung cột thiếu. Gọi một lần khi khởi động."""
    async with pool.connection() as conn:
        for stmt in _CREATE_SQL:
            await conn.execute(stmt)


async def log_turn(
    pool: AsyncConnectionPool,
    *,
    user_id: str,
    role: str | None,
    question: str,
    status: str,
    duration_ms: int | None = None,
    thread_id: str | None = None,
    trace: Optional[TurnTrace] = None,
) -> Optional[int]:
    """Ghi một lượt hỏi, trả id dòng vừa ghi (None nếu lỗi). status: 'ok', 'error', 'busy'..."""
    t = trace or TurnTrace()
    try:
        async with pool.connection() as conn:
            cur = await conn.execute(
                "INSERT INTO agent_state.audit_log "
                "(user_id, user_role, thread_id, question, status, duration_ms, intent, period_start, "
                " period_end, ready_tool, route, tool_calls, sql_executed, models, llm_calls, "
                " input_tokens, output_tokens, cache_read_tokens, cache_write_tokens) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s, %s, %s, %s, %s, %s) "
                "RETURNING id",
                (user_id, role, thread_id, question[:_MAX_QUESTION_CHARS], status, duration_ms,
                 t.intent, t.period_start, t.period_end, t.ready_tool, t.route or None,
                 json.dumps(t.tool_calls, ensure_ascii=False, default=str) if t.tool_calls else None,
                 t.sql or None, t.models or None, len(t.llm_calls) if trace else None,
                 t.total("input") if trace else None, t.total("output") if trace else None,
                 t.total("cache_read") if trace else None, t.total("cache_write") if trace else None),
            )
            row = await cur.fetchone()
    except Exception:
        logger.exception("Không ghi được audit_log (user_id=%s)", user_id)
        return None
    if not row:
        return None
    return row["id"] if isinstance(row, dict) else row[0]


async def set_feedback(pool: AsyncConnectionPool, audit_id: int, user_id: str, value: int) -> bool:
    """Lưu 👍 (1) / 👎 (-1) cho một lượt hỏi. Chỉ chính người hỏi chấm được lượt của mình.
    Trả False nếu không tìm thấy (đã bị xoá vì quá hạn, hoặc không phải lượt của người này). Không raise."""
    if value not in (1, -1):
        return False
    try:
        async with pool.connection() as conn:
            cur = await conn.execute(
                "UPDATE agent_state.audit_log SET feedback = %s, feedback_at = now() "
                "WHERE id = %s AND user_id = %s",
                (value, audit_id, user_id),
            )
            return (cur.rowcount or 0) > 0
    except Exception:
        logger.exception("Không lưu được phản hồi (audit_id=%s)", audit_id)
        return False