# Nyna AI Agent — trợ lý phân tích dữ liệu kinh doanh trên Telegram

Bot Telegram trả lời câu hỏi kinh doanh của chuỗi Nyna bằng số liệu thật trong kho dữ liệu iPOS
(bán hàng, schema `dwh`) và kho nguyên vật liệu (NVL, schema `nvl`),
xây bằng **LangGraph + Claude + PostgreSQL**, chạy 24/7 trên Windows Server (hoặc Docker).

Người dùng nhắn tự nhiên, ví dụ *"doanh thu tuần này so với tuần trước?"*, *"món nào bán chậm tháng 10?"*,
*"sữa đặc còn bao nhiêu ở các quán?"*, *"cho tôi dashboard tổng quan"*. Bot hiểu câu hỏi, tự viết và chạy câu `SELECT` (chỉ đọc), rồi trả lời
kèm số liệu hoặc gửi link dashboard. Mỗi sáng bot tự gửi **báo cáo sáng** cho các boss và manager đã đăng ký.

> - Không dùng n8n: bot nhận tin trực tiếp từ Telegram bằng long polling, không cần mở port hay webhook.
> - Ngoài báo cáo sáng, bot chỉ làm việc khi có người hỏi; không có cảnh báo tự động nào khác.

---

## Mục lục

1. [Tính năng](#tính-năng)
2. [Kiến trúc](#kiến-trúc)
3. [Lệnh Telegram](#lệnh-telegram)
4. [Phân quyền](#phân-quyền)
5. [Kho NVL](#kho-nvl)
6. [Google Sheet (khối ads)](#google-sheet-khối-ads)
7. [Dashboard](#dashboard)
8. [Báo cáo sáng](#báo-cáo-sáng)
9. [Tri thức nghiệp vụ và prompt](#tri-thức-nghiệp-vụ-và-prompt)
10. [Cài đặt](#cài-đặt)
11. [Biến môi trường](#biến-môi-trường)
12. [Vận hành](#vận-hành)
13. [Kiểm thử và đánh giá](#kiểm-thử-và-đánh-giá)
14. [Xử lý sự cố](#xử-lý-sự-cố)
15. [Trạng thái và việc còn dở](#trạng-thái-và-việc-còn-dở)

---

## Tính năng

- **Hỏi đáp bằng tiếng Việt tự nhiên** qua Telegram, chỉ chat riêng, chỉ người có trong danh sách.
- **Nhiều agent chuyên trách** (LangGraph): Analyst hiểu câu hỏi, Coder viết và chạy SQL, bước cuối soạn câu trả lời.
  Dashboard dựng bằng code từ trang mẫu + SQL viết sẵn, **không tốn token LLM**. Mỗi agent có model, số bước và timeout riêng (`config/agents.yaml`).
- **Thời gian do code tính, không để LLM đoán**: "hôm qua", "tuần này", "tháng 10/2026", "từ 1/11 đến 5/11"...
  được đổi ra ngày bằng `app/agent/periods.py` (giờ Việt Nam, tuần bắt đầu thứ Hai).
- **Dashboard HTML** dựng từ template cố định, gửi bằng link (Cloudflare Tunnel): 5 trang chính
  (Doanh thu, Cửa hàng, Nền tảng giao hàng, Sản phẩm, Hành vi khách hàng) + 3 trang bổ sung (Khách hàng & thành viên,
  Đơn online, Kho NVL); có bộ lọc, so sánh kỳ trước, heatmap, bảng chéo, biểu đồ thác nước; sáng/tối theo máy người xem.
- **Báo cáo sáng** cho boss và manager: SQL viết sẵn, không qua LLM; đúng giờ, không gửi trùng, gửi bù khi restart;
  so với mục tiêu tháng khai báo trong `config/targets.yaml`; gõ `/reply` để hỏi tiếp trong ngữ cảnh báo cáo.
- **Kho NVL**: tồn kho, xuất hủy, hao hụt so với định mức, giá mua lệch, điều chuyển treo, độ phủ định mức,
  chi phí NVL theo cửa hàng, qua tool `nvl_report` (SQL viết sẵn) hoặc SELECT tự viết trên schema `nvl`.
  Schema dữ liệu thô `nvl_raw` bị chặn cứng với mọi người.
- **Phân quyền 3 tầng**: role (`boss`, `manager`, `staff`), cấp quản trị (`owner`, `admin`, thường) và
  **khối dữ liệu** cấp riêng cho nhân viên (có hạn dùng).
- **An toàn**: chỉ `SELECT` (guard bằng sqlglot), kết nối PostgreSQL chỉ-đọc, che cột cá nhân của khách,
  `statement_timeout`, giới hạn số dòng, rate limit, audit log (câu hỏi, SQL, token, phản hồi 👍/👎).

---

## Kiến trúc

```
Telegram (boss / manager / staff)
      │ long polling
      ▼
┌────────────────────────── tiến trình agent (1 worker) ──────────────────────────┐
│ telegram/bot ─► middleware: chỉ chat riêng, chỉ người trong agent_state.users    │
│      │          lệnh cố định (/new, /sessions, /capquyen...) xử lý bằng code     │
│      ▼                                                                          │
│ runner: khoá theo phiên, rate limit, giới hạn bước + timeout, báo "đang phân tích"│
│      ▼                                                                          │
│ LangGraph (graph v2)                                                            │
│   START ─► supervisor ─┬─► analyst ─────────────────────► supervisor            │
│                        ├─► dashboard (code) ─────────────► supervisor            │
│                        ├─► coder ◄──► coder_tools ───────► supervisor            │
│                        ├─► chat ─► END        (soạn câu trả lời cuối)            │
│                        └─► END                (báo cáo / dashboard đã xong)      │
│      │                                                                          │
│      ▼  guard.py (chỉ SELECT) + permissions.py (role + khối dữ liệu)             │
│ PostgreSQL kinh doanh, schema dwh + nvl (role agent_readonly, chỉ đọc)          │
│   nvl_raw: bị chặn ở guard.py, permissions.py và REVOKE trên role               │
│ PostgreSQL agent_app, schema agent_state                                        │
│   users · chat_sessions · checkpoint · scope_grants · audit_log · report_state  │
│                                                                                 │
│ Tác vụ nền: bot polling · dọn dashboard hết hạn (5 phút) · dọn phiên/audit cũ    │
│             (mỗi giờ) · gửi báo cáo sáng (kiểm tra mỗi 60 giây)                  │
│ FastAPI: chỉ còn /api/v1/health*, nghe 127.0.0.1:8080                            │
└─────────────────────────────────────────────────────────────────────────────────┘
        │ ghi file <48 hex>.html vào DASHBOARD_DIR
        ▼
 web dashboard (nginx hoặc app/dashboard_web.py, 127.0.0.1:8081) ◄── Cloudflare Tunnel ──► Internet
```

### Một câu hỏi đi qua graph thế nào

| Bước | Node | Việc làm | Model mặc định |
|---|---|---|---|
| 1 | `supervisor` | Điều phối bằng luật, **không gọi LLM**. Câu chào hỏi đi thẳng tới `chat`; "báo cáo hôm nay" dựng ngay báo cáo như bản 7h sáng; "dashboard", "dashboard tổng quan tuần trước/tháng này" (và `/dashboard` không kèm gì) dựng ngay trang tổng quan, bỏ qua cả Analyst | — |
| 2 | `analyst` | Đổi câu hỏi thành `AnalysisBrief` (intent, chỉ số, chiều, bộ lọc, cụm thời gian, `ready_tool`). Cụm thời gian được `periods.py` đổi ra ngày. Câu hỏi mơ hồ thì điền `clarify_question` (xem dưới bảng) | Haiku |
| 3 | `coder` | Lấy số liệu: ưu tiên tool phân tích dùng SQL viết sẵn (`business_snapshot`, `compare_periods`, `analyze_trend`, `explain_change`; kho NVL: `nvl_report`), không đủ thì tự viết `SELECT`. Câu có `ready_tool` (một tool viết sẵn trả lời trọn) chạy bằng `fast_model` và không gửi kèm ví dụ SQL | Sonnet (tự viết SQL) / Haiku (`ready_tool`) |
| 3' | `dashboard` | Chỉ chạy khi cần biểu đồ/dashboard, **không gọi LLM**: dựng các trang có sẵn (`brief.dashboard_pages`, kỳ trong brief) bằng SQL viết sẵn, trả link. Yêu cầu chỉ là dashboard thì node này viết luôn câu trả lời và kết thúc lượt (không qua Coder, không qua `chat`) | — |
| 4 | `chat` | Soạn câu trả lời cuối bằng tiếng Việt từ dữ liệu đã thu thập + link dashboard nếu có (prompt `supervisor.md`, model của `supervisor`) | Haiku |

**Hỏi lại khi câu hỏi mơ hồ.** Analyst điền `clarify_question` khi thiếu thông tin không đoán được mà đoán sai thì
trả lời sai hẳn: đối tượng không rõ ("cửa hàng đó", "bài đó"), không rõ so sánh cái gì, xin đánh giá/quyết định
("có nên chạy ads tiếp không") mà thiếu đối tượng hoặc tiêu chí. Khi đó `supervisor` gửi câu hỏi lại làm câu trả lời
của lượt và dừng (chỉ tốn 1 lần gọi Analyst, không chạy coder/chat). Người dùng trả lời ở tin kế tiếp, Analyst ghép
với câu hỏi gốc trong lịch sử. **Mỗi lần chỉ hỏi lại 1 lượt**: lượt ngay sau câu hỏi lại luôn được trả lời, phần còn
thiếu thì tự chọn cách hiểu (cờ `clarify_asked` / `may_clarify` trong state). Chỉ thiếu thời gian hoặc có cách hiểu
thông dụng ("bán chạy" = theo doanh thu) thì không hỏi lại. Trong nhật ký, lượt hỏi lại có tool `hoi_lai`.

Chống lặp: tổng số lần chuyển giữa các agent tối đa `max_handoffs` (8); mỗi worker tối đa `max_steps` vòng tool.
Lượt lỗi, quá giờ hoặc quá bước thì phiên bị xoá để không để lại hội thoại dở dang.

### Reviewer (tuỳ chọn, mặc định tắt)

`app/agent/nodes/reviewer.py` soát câu trả lời cuối trước khi gửi: `... → chat → reviewer → END`.
Bật bằng `config/agents.yaml` → `agents.reviewer.enabled: true` rồi restart; tắt thì graph không có node này.

| Lớp | Làm gì | Chi phí |
|---|---|---|
| 1. Kiểm tra số bằng code | Mọi con số trong câu trả lời phải đối chiếu được với dữ liệu đã truy vấn (hiểu số rút gọn "41,5 triệu", %, chênh lệch, tỉ lệ, AOV). Bỏ qua ngày, giờ, link, số ≤ 10 | Không tốn |
| 2. LLM soát lại (`prompts/reviewer.md`) | Chỉ chạy khi lớp 1 thấy số lạ, khi intent nằm trong `llm_intents` (mặc định `explain_change`), hoặc `mode: always`. Bản sửa chỉ được dùng nếu qua được lớp 1 | 1 lượt gọi Sonnet |

Vẫn còn số chưa đối chiếu được thì giữ câu trả lời gốc và thêm dòng "⚠️ Lưu ý" (tắt bằng `add_note: false`).
Reviewer lỗi hoặc quá giờ thì không chặn câu trả lời.

### Tool của từng agent

| Agent | Tool | Ghi chú |
|---|---|---|
| coder | `business_snapshot`, `compare_periods`, `analyze_trend`, `explain_change` | Dùng SQL trong `app/agent/queries/` nên số liệu khớp báo cáo sáng |
| coder | `nvl_report` | Kho NVL bằng các file `app/agent/queries/nvl_*.sql` (xem [Kho NVL](#kho-nvl)) |
| coder | `get_period_events`, `get_business_targets`, `get_date_range`, `get_business_knowledge` | Tri thức: sự kiện trong kỳ, mục tiêu, đổi cụm thời gian, tài liệu nghiệp vụ |
| coder | `list_tables`, `describe_table`, `get_sample_rows`, `run_select_query` | Tự viết `SELECT` khi tool trên không trả lời được; `list_tables` liệt kê cả `dwh` và `nvl` (lọc theo quyền) |
| coder | `ads_performance` | Chi phí & hiệu quả quảng cáo Meta (báo cáo Adsplus theo ngày × chiến dịch, khối `ads`): chi tiêu, CPM/CPC/CTR, tin nhắn, tương tác, chấm theo ngưỡng, cảnh báo, lũy kế tháng so với ngân sách, Ads / Doanh thu (xem [Google Sheet](#google-sheet-khối-ads)) |
| coder | `read_google_sheet` | Đọc trực tiếp một tab Google Sheet của khối API (hiện là `ads`, xem [Google Sheet](#google-sheet-khối-ads)); chỉ gắn khi `scopes.yaml` có khối Google Sheet |
| coder | `list_business_apis`, `call_business_api` | Gọi endpoint HTTP của khối API (house, misa... khi có); chỉ gắn khi `scopes.yaml` có connector `type: http` |

Tool đọc database đều kiểm tra quyền của người hỏi. Mỗi lượt, system prompt ghi rõ vai trò và các khối dữ liệu
người hỏi được xem ("Khối dữ liệu được xem: coffee (Nyna Coffee (iPOS)), nvl (Kho nguyên vật liệu (NVL))."). Cụm "cùng kỳ năm ngoái/tháng trước"
không được tự đoán: tool báo lỗi để agent truyền khoảng ngày cụ thể.

### Nguyên tắc thiết kế

1. **Khoảng thời gian do code tính**, LLM chỉ chép lại cụm từ người dùng nói.
2. **Dữ liệu chỉ đọc**: SQL do LLM viết phải qua `app/db/guard.py`; kết nối PostgreSQL ép `read_only`.
3. **Quyền do server quyết định**: role tra từ `agent_state.users`, không tin gì trong nội dung tin nhắn.
4. **Số liệu cố định dùng SQL viết sẵn**: báo cáo sáng, đường tắt "báo cáo hôm nay", trang dashboard mẫu.
5. **Một worker duy nhất**: khoá phiên, rate limit và lịch báo cáo nằm trong RAM. Không chạy nhiều bản.

---

Không có trong repo (nằm trong `.gitignore`, phải tự tạo): `.env`, `config/users_seed.yaml`, `config/reports.local.yaml`, `sql/` (script tạo role),
`data/`. Riêng `static/chart.umd.min.js` (Chart.js) **có** trong repo; các file khác trong `static/` bị bỏ qua.

---

## Lệnh Telegram

| Lệnh | Ai dùng | Tác dụng |
|---|---|---|
| `/start`, `/help` | Mọi người dùng | Giới thiệu, hướng dẫn (hiện thêm lệnh theo quyền) |
| `/myid` | **Mọi người, kể cả người lạ** | Xem Telegram ID để gửi cho admin |
| `/new` | Mọi người dùng | Bắt đầu cuộc trò chuyện mới |
| `/sessions` | Mọi người dùng | Xem, chuyển hoặc xoá các cuộc trò chuyện |
| `/tuan`, `/thang` | Mọi người dùng | Tình hình kinh doanh tuần này / tháng này (trong khối được xem) |
| `/suyluan <câu hỏi>` | Mọi người dùng | Phân tích sâu cho riêng câu đó (model mạnh, nêu nguyên nhân và đề xuất), chậm và tốn hơn câu thường. Không gõ lệnh thì trả lời bằng model thường, kể cả câu "vì sao" |
| `/dashboard [yêu cầu]` | Mọi người dùng có khối dữ liệu trong database | Không kèm gì: dashboard tổng quan tuần trọn vẹn gần nhất. Ghi thêm yêu cầu sau lệnh, ví dụ `/dashboard doanh thu tuần trước` |
| `/quyen` | Mọi người dùng | Xem mình được xem những khối dữ liệu nào |

**Báo cáo sáng** (role `boss` và `manager`):

| Lệnh | Tác dụng |
|---|---|
| `/baocao` | Xem cấu hình báo cáo sáng của mình |
| `/baocao_tat`, `/baocao_bat` | Tắt / bật báo cáo sáng |
| `/baocao_gio 07:30` | Đổi giờ nhận (chỉ khi `manager_can_change_time: true`) |
| `/reply [câu hỏi]` | Chuyển sang cuộc trò chuyện của báo cáo gần nhất và hỏi tiếp |

**Cấp khối dữ liệu cho nhân viên** (boss, manager):

| Lệnh | Tác dụng |
|---|---|
| `/capquyen <id> <khối> [số giờ]` | Cấp quyền xem một khối (`coffee`, `nvl`), bỏ trống số giờ là không giới hạn |
| `/thuhoi <id> <khối\|all>` | Thu hồi quyền |
| `/quyen <id>` | Xem nhân viên đang được xem những khối nào |

**Quản trị người dùng** (admin, owner):

| Lệnh | Tác dụng |
|---|---|
| `/users` | Danh sách người dùng |
| `/adduser <id> <role> [tên]` | Thêm người hoặc đổi role |
| `/addadmin <id> <role> [tên]` | Thêm hoặc nâng lên admin |
| `/removeadmin <id>` | Gỡ quyền admin |
| `/removeuser <id>` | Xoá người dùng và toàn bộ cuộc trò chuyện của họ |

Ngoài lệnh, mọi tin nhắn thường đi qua agent. Các câu chào hỏi và câu "báo cáo hôm nay / hôm qua / sáng" được
xử lý bằng đường tắt, không tốn lượt gọi LLM.

Phiên hội thoại: mỗi người tối đa **5** cuộc; cuộc nào **7 ngày** không dùng bị xoá; trần **14 ngày** kể từ lúc tạo.
Thread báo cáo sáng không tính vào hạn mức và giữ 3 ngày. Tin gửi lúc bot đang tắt mà cũ hơn 10 phút bị bỏ qua.

---

## Phân quyền

| Tầng | Cách hoạt động | Nơi khai báo |
|---|---|---|
| Role | `boss`, `manager`: xem mọi bảng trong `dwh` và `nvl`. `staff`: mặc định không xem gì | `ROLE_TABLES` trong `app/agent/permissions.py`, `role_scopes` trong `config/scopes.yaml` |
| Khối dữ liệu | Dữ liệu chia theo khối. Hiện có `coffee` (bán hàng iPOS, `dwh.*`), `nvl` (kho nguyên vật liệu, `nvl.*`) và `ads` (kế hoạch quảng cáo, Google Sheet); `house`, `base` (qua API) để sẵn mẫu | `config/scopes.yaml` |
| Schema cấm | `nvl_raw` (Excel iPOS thô) bị chặn với **mọi** role, mọi khối cấp riêng, kể cả khi `DB_SCHEMA` đặt nhầm. Viết cứng trong code, không mở được bằng cấu hình | `BLOCKED_SCHEMAS` trong `app/db/guard.py` |
| Cấp riêng cho staff | Boss/manager cấp khối bằng `/capquyen`, có thể đặt hạn; hiệu lực ngay | bảng `agent_state.scope_grants` |
| Cấp quản trị | `owner` đúng 1 người; `admin` tối đa 5 người; còn lại là thường | cột `admin_level` trong `agent_state.users` |

- Người ngoài bảng `users` bị bỏ qua im lặng (chỉ ghi log), riêng `/myid` vẫn trả lời. Bot không nhận tin trong group.
- PostgreSQL chỉ có **một** role chỉ-đọc dùng chung (`agent_readonly`); phân quyền theo role do code đảm nhiệm.
  Số điện thoại, email, địa chỉ, ngày sinh của khách phải được **che ở mức database** (role không có quyền đọc các cột này).
- Dashboard gửi bằng link, **ai có link đều xem được** cho tới khi hết hạn.
- Bảng gốc `dwh.dim_channel`, `dwh.dim_item` bị chặn với mọi role (dùng view `dwh.v_channel`, `dwh.v_item`).

---

## Kho NVL

Dữ liệu kho nguyên vật liệu nạp từ báo cáo Excel kho của iPOS, đã làm sạch vào schema `nvl`, **cùng database**
với `dwh` nên JOIN chéo được (kho cửa hàng ghép với cửa hàng qua `nvl.dim_warehouse.fabi_store_id = dwh.dim_store.pos_id`).
Số liệu kho cập nhật theo lần nạp file, không liên tục như bán hàng: câu trả lời luôn nêu ngày tồn / kỳ kiểm kê.

- **Ai xem được:** boss, manager (khối `nvl`); staff phải được cấp `/capquyen <id> nvl`.
- **Tri thức:** `app/agent/knowledge/nvl_context.md` (bảng nào cho câu hỏi nào, 10 quy tắc bắt buộc: đơn vị, kỳ kiểm kê,
  điều chuyển nội bộ, giá NULL = chưa có giá...) được nạp vào system prompt của coder.
- **Tool `nvl_report`** (`app/agent/tools/nvl_tools.py`): chạy SQL viết sẵn, kỳ do `periods.py` tính, qua `guard` và kiểm tra quyền.

  | `report` | File SQL | Nội dung |
  |---|---|---|
  | `stock_on_hand` | `nvl_stock_on_hand.sql` | Tồn kho tại ngày gần nhất ≤ ngày cuối kỳ của từng kho; `warehouse_code` (tuỳ chọn) lọc một kho |
  | `waste` | `nvl_waste.sql` | Xuất hủy theo kho × NVL |
  | `usage_variance` | `nvl_usage_variance.sql` | Tiêu hao thực tế so với định mức theo kỳ kiểm kê (dương = dùng lố), đánh dấu NVL vượt mức hao hụt cho phép |
  | `purchase_price_alerts` | `nvl_purchase_price_alerts.sql` | Giá mua lệch (tăng hoặc giảm) so với lần mua trước từ ngưỡng % trở lên, hoặc giá 0. Ngưỡng xem bên dưới |
  | `transfer_pending` | `nvl_transfer_pending.sql` | Phiếu điều chuyển chưa nhận / lệch số lượng |
  | `bom_coverage` | `nvl_bom_coverage.sql` | Độ phủ định mức: tỉ lệ dòng bán đã trừ được NVL |
  | `cost_by_store` | `nvl_cost_by_store.sql` | Chi phí NVL định mức theo cửa hàng (để so với doanh thu) |

  Tham số trong các file này: `from_date`, `to_date`, `as_of`, `warehouse_code`, `min_pct` (khác bộ `start`/`end`
  của báo cáo sáng). Tối đa 200 dòng mỗi lần, bị cắt thì tool báo rõ.
- **Ngưỡng kho NVL** đặt trong `config/thresholds.yaml`, mục `nvl`, ghi số phần trăm. Sửa số là có hiệu lực ngay,
  không cần restart:

  ```yaml
  nvl:
    purchase_price_change_pct: 20   # giá mua lệch so với lần trước từ 20% trở lên thì báo (purchase_price_alerts)
    usage_variance_allowed_pct: 3   # hao hụt cho phép: dùng lố tối đa 3% so với định mức (usage_variance)
  ```

  - **Lệch giá mua:** cột `pct_vs_prev` lưu dạng phần trăm (20 = 20%). Để `null` hoặc ghi sai (0, số âm, chữ) thì coi
    như chưa đặt: tool yêu cầu truyền ngưỡng, không tự đoán.
  - **Hao hụt cho phép:** tính theo % số lượng của từng NVL trong mỗi kỳ kiểm kê, `100 × (thực tế − định mức) / định mức`,
    **chỉ chiều dùng lố**. Mỗi dòng (kho × NVL) được ghi `VƯỢT mức cho phép`, `trong mức cho phép` (gồm cả dùng ít
    hơn định mức) hoặc `không đánh giá được` (định mức = 0); dòng vượt lên đầu, kèm dòng tóm tắt số dòng vượt.
    Mức này cũng được đưa vào prompt của coder để SELECT tự viết (vd hao hụt theo kho) so cùng một mức.
    Chưa đặt thì vẫn xem số liệu nhưng không kết luận vượt / thất thoát.
  - Người hỏi nói mức khác trong câu ("giá mua lệch trên 30%", "NVL nào hao hụt quá 5%") thì dùng mức đó cho riêng câu
    hỏi, file không đổi.
  Câu trả lời luôn nêu ngưỡng đã dùng và lấy từ đâu.
- Câu hỏi không khớp mục nào thì coder tự viết `SELECT` trên `nvl.*` (ví dụ 20–22 trong `sql_examples.md`).
- "Giá vốn" luôn là giá vốn hệ thống tính trong `nvl` (bình quân gia quyền tháng), không dùng `dwh.fact_sale_items.cost_price`.
- Dashboard kho: trang `kho_nvl` (tồn kho ngày cuối kỳ, nhập mua, tiêu hao định mức, hao hụt; xem [Dashboard](#dashboard)).
  Câu hỏi kho chi tiết hơn (hao hụt theo kỳ kiểm kê, giá mua lệch, điều chuyển) thì trả lời bằng số liệu trong tin nhắn.

---

## Google Sheet (khối ads)

Khối `ads` là sheet kế hoạch chạy quảng cáo (bài nào đang chạy/đã tắt, nền tảng, mục tiêu, nội dung, đối tượng,
ngân sách hàng ngày). Bot **đọc sheet ngay lúc được hỏi** bằng tool `read_google_sheet` (giữ bản đọc 30 giây,
`cache_seconds`), không chép vào database. Ví dụ: "đang chạy bao nhiêu quảng cáo Facebook, tổng ngân sách mỗi ngày?".

- Khai báo: khối `ads` + connector `ads_sheet` (`type: google_sheet`) trong `config/scopes.yaml`; ID sheet đặt trong
  `.env` (`ADS_SHEET_ID`, phần giữa `/d/` và `/edit` trên link); mỗi tab bot được đọc khai báo `gid` và mô tả.
- Quyền: boss/manager xem được; staff cần `/capquyen <id> ads`.
- Tool lọc dòng theo cột (không phân biệt hoa thường/dấu; ô tích TRUE/FALSE và số phải bằng đúng), chọn cột, bỏ các
  dòng chỉ có STT/ô tích, và tự cộng các cột số (vd ngân sách) để LLM không phải tự cộng. Analyst đánh dấu
  `ready_tool = read_google_sheet` nên câu hỏi quảng cáo chạy bằng model rẻ.
- **Hiện tại** (`auth: {type: none}`): đọc link xuất CSV công khai, sheet phải chia sẻ "ai có link đều xem được".
  Ai có link cũng đọc được kế hoạch và ngân sách.
- **Chuyển sheet sang riêng tư** (không sửa code):
  1. Google Cloud: tạo project, bật **Google Sheets API**, tạo service account, tải file khoá JSON.
  2. Chép file khoá lên máy chạy bot (ngoài thư mục git), thêm vào `.env`: `GOOGLE_SA_KEY_FILE=C:\...\nyna-sa.json`.
  3. Chia sẻ sheet cho email service account (`...@....iam.gserviceaccount.com`) quyền **Viewer**, rồi tắt chia sẻ link.
  4. `config/scopes.yaml`: đổi `auth: {type: none}` thành `auth: {type: service_account, key_file_env: GOOGLE_SA_KEY_FILE}`.
  5. `pip install -r requirements.txt` (cần `google-auth`) rồi restart `NynaAgent`.

### Chi phí & hiệu quả quảng cáo (báo cáo Adsplus)

Cùng file sheet có các tab báo cáo Meta Ads theo ngày × chiến dịch do Adsplus đổ về, mỗi page một tab (`ads_hn`
FB Hà Nội, `ads_sg` FB Sài Gòn, `ads_ig` Instagram) và tab ngưỡng hợp lý của Marketing (`ads_nguong`). Chỉ cần
**một** link/ID cho cả file (`ADS_SHEET_ID`); từng tab khai báo `gid` trong `config/scopes.yaml`.

- **Ba nhãn: `ads coffee`, `ads ucav`, `ads mupi`.** Người dùng phải nói rõ nhãn; chưa nói thì bot hỏi lại, không tự chọn.
  Chỉ gõ "ads ucav" thì bot hỏi cần dashboard hay số liệu. Nhận diện bằng code (`app/agent/ads_brand.py`).
  UCAV đọc tab `ads_ucav` (đã gồm bài IG; tab `ads_ucav_ig` chỉ lấy lượt follow), MupiLand đọc tab `ads_mupiland`.
  Cấu hình: `config/ads_ucav.yaml`, `config/ads_mupi.yaml` (ngưỡng, kế hoạch/ngày, nhóm nội dung; tự nạp).
- Hỏi đáp: tool `ads_performance` ("hôm qua ads coffee hết bao nhiêu?", "chi phí ads ucav tháng này?").
  Không nêu ngày = ngày trọn vẹn mới nhất (hôm nay đang chạy dở thì lấy hôm qua).
- Dashboard: trang `chi_phi_ads` ("dashboard ads coffee", "dashboard ads ucav tháng 11", cả qua `/dashboard`).
  UCAV và MupiLand: trang Hằng ngày, Theo tuần, Tổng quan tháng (`ads_house.py` + `ads_house_template.py`). Coffee:
  trang Tổng quan tháng (lũy kế so với ngân sách/kế hoạch, dự báo, 6 tháng theo page, Ads / Doanh thu, nhóm nội
  dung, cảnh báo) và trang Hằng ngày (chọn ngày, lọc page / loại ads / nhóm nội dung). Dựng bằng code, không tốn token.
- Cấu hình `config/ads_report.yaml` (**tự nạp**, không cần restart): tên cột, loại ads (TT/Mess/IG) và kết quả
  dùng để chấm, page → nền tảng, nhóm nội dung theo từ khoá, ngưỡng dự phòng, **ngân sách / KPI doanh thu từng
  tháng** (`monthly_kpi`, thêm tháng mới mỗi tháng) và KPI theo nguồn doanh thu.
- Đọc sheet: ngày ghi không năm (suy ra từ ngày gần nhất), ngày bắt đầu khi ô ngày đổi hoặc ô "Tổng chi tiêu theo
  ngày" có số (ngày gõ trùng thì hiểu là ngày kế tiếp và báo lại), tiêu đề tiếng Anh được ưu tiên, tab không có cột
  click thì click = chi tiêu ÷ CPC (đánh dấu ước tính).
- Chi tiêu là số Adsplus báo, chưa gồm phí 15% + VAT 8%. Ads / Doanh thu dùng doanh thu toàn chuỗi từ `dwh`
  (`queries/ads_revenue_by_month.sql`), chỉ ghép khi cùng kỳ; người không có quyền `dwh` vẫn xem được phần ads.

---

## Dashboard

### Các trang có sẵn

Khai báo trong `app/agent/tools/dashboard_presets.py`. Mỗi trang = bộ lọc + KPI + khối biểu đồ + một mẫu SQL có tham số ngày.

| Trang (preset) | Nội dung |
|---|---|
| `tong_quan` — Doanh thu (tổng quan bán hàng toàn chuỗi) | 6 KPI so với kỳ trước: doanh thu thuần, số hóa đơn, giá trị TB/hóa đơn, doanh thu TB/ngày, tổng giảm giá, tỷ lệ hóa đơn hủy; doanh thu theo ngày; thác nước từ doanh thu gộp đến thuần (giảm giá món, giảm giá hóa đơn, khác); xếp hạng cửa hàng; doanh thu theo khung giờ; phương thức thanh toán. Lọc theo cửa hàng và kênh bán (Tại cửa hàng / Nền tảng giao hàng / Dịch vụ khác) |
| `cua_hang` — Cửa hàng | Số đơn, AOV, Số món/đơn theo cửa hàng (kỳ này vs kỳ trước); bảng chỉ số cửa hàng có ± kỳ trước và dòng Tổng |
| `nen_tang` — Nền tảng giao hàng | Chỉ GrabFood, ShopeeFood, Xanh SM. KPI doanh thu nền tảng, doanh thu thực nhận (sau hoa hồng), số đơn, giá trị TB/đơn, tỷ trọng trên tổng doanh thu, tỷ lệ hoa hồng; doanh thu theo ngày của từng nền tảng; doanh thu và số đơn theo giờ; tỷ trọng doanh thu; bảng so sánh hiệu quả nền tảng; doanh thu nền tảng theo cửa hàng |
| `san_pham` — Sản phẩm | Top 10 món bán chạy và bán thấp nhất; doanh thu theo nhóm món (kỳ này vs kỳ trước); bảng chéo tỉ trọng nhóm món trong từng nền tảng |
| `hanh_vi` — Hành vi khách hàng | Heatmap số đơn theo thứ × giờ và cửa hàng × giờ; số đơn trung bình mỗi giờ theo khung Sáng/Ngày/Đêm |
| `hoi_vien` (bổ sung) — Khách hàng & thành viên | Khách thành viên mua hàng, khách mới, tỷ lệ quay lại, doanh thu và AOV thành viên, tần suất mua TB (so kỳ trước); khách mới và quay lại theo ngày; doanh thu theo hạng thành viên; top khách hàng thành viên; AOV thành viên và khách vãng lai theo cửa hàng |
| `don_online` (bổ sung) — Đơn online & đối tác giao hàng | Số đơn, GMV, tỉ lệ hủy, thời gian xác nhận theo ngày và nền tảng; khuyến mãi quán chịu vs đối tác chịu; đơn theo giờ đặt; chỉ số theo cửa hàng |
| `chi_phi_ads` (bổ sung) — Chi phí Ads | Google Sheet báo cáo Adsplus (khối `ads`), dựng riêng bằng `tools/ads_dashboard.py` + `ads_template.py`; xem [Chi phí & hiệu quả quảng cáo](#chi-phí--hiệu-quả-quảng-cáo-báo-cáo-adsplus). Chỉ người được xem khối `ads` |
| `kho_nvl` (bổ sung) — Kho nguyên vật liệu | Schema `nvl`: giá trị tồn kho (ngày cuối kỳ), số ngày tồn kho, giá trị nhập mua, tiêu hao định mức, tỷ lệ hao hụt (hủy ÷ tiêu hao định mức), số NVL tồn âm; nhập mua và tiêu hao theo ngày; nhập mua theo nhà cung cấp; bảng theo kho; top NVL nhập mua (giá mua so với kỳ trước). Chỉ người được xem khối `nvl` |
| `default` | Tự do: agent tự viết SQL và khai báo khối |

5 trang đầu là `REPORT_PAGES` (dựng khi không chọn trang). Danh sách nền tảng giao hàng (`NEN_TANG_SOURCE_IDS`) và nguồn
"Dịch vụ khác" (`DICH_VU_KHAC_SOURCES`) là mã cố định trong `dashboard_presets.py`. Khai báo preset sai thì
`validate_presets()` báo lỗi ngay khi import, app không khởi động.

Quy ước dataset: mỗi dòng ở mức chi tiết, số đo cộng được; cột `ky` (`nay` / `truoc` / `cu`) và `ngay_qd`
(ngày đã dịch về kỳ này) để so sánh kỳ trước; chỉ số tỉ lệ khai báo `agg: "ratio"`. Trình duyệt tự lọc và
cộng gộp, không gọi lại server. Kỳ dài tối đa 92 ngày.

Dùng trong code:

```python
from app.agent.tools.dashboard_presets import build_report
from app.agent.tools.dashboard_template import render_html, logo_data_uri

payload = build_report("2026-11-02", "2026-11-08", run_query,          # run_query(sql) -> (cols, rows)
                       pages=["tong_quan"], logo=logo_data_uri("nyna.png"))
html = render_html(payload)   # luôn dùng render_html: nó thoát </script> và đổi Decimal/date/NaN
```

Dashboard trong bot **chỉ dựng từ các trang có sẵn** ở trên, hoàn toàn bằng code (node `dashboard`,
`dashboard_tools.build_preset_dashboard`): bố cục và SQL đã viết sẵn nên phần dựng dashboard không tốn token.

| Yêu cầu | Đường đi | LLM được gọi |
|---|---|---|
| "dashboard", "dashboard tổng quan tuần trước / tháng này", `/dashboard` không kèm gì | đường tắt → trang `tong_quan` | không có |
| "dashboard cửa hàng tháng 11", "/dashboard nền tảng tuần này" | Analyst chọn `dashboard_pages` + cụm thời gian → node `dashboard` → kết thúc | chỉ Analyst (Haiku, câu ngắn) |
| Câu hỏi số liệu kèm "vẽ biểu đồ" | node `dashboard` → Coder → `chat` (đưa link vào câu trả lời) | như câu hỏi thường |
| Không khớp trang nào (`dashboard_pages: ["custom"]`) | không dựng, trả danh sách trang có sẵn | chỉ Analyst |

`pages` rỗng = 5 trang chính; không nêu kỳ = tuần trọn vẹn gần nhất; trang dùng chung SQL chỉ truy vấn một lần.
Tool `create_dashboard` (gồm cách tự khai báo `dashboards=[{preset: "default", dataset_sql, ...}]`) vẫn còn trong
`dashboard_tools.py` để dùng thủ công / test nhưng không gắn cho agent nào.
Mọi câu SQL (kể cả SQL mẫu) đều qua `guard` và kiểm tra quyền của người hỏi; staff chưa được cấp khối bị từ chối.

### Cách gửi dashboard

1. Agent ghi file `<48 ký tự hex>.html` (192 bit ngẫu nhiên) vào `DASHBOARD_DIR`.
2. Web dashboard phục vụ thư mục đó chỉ-đọc: nginx (`nginx-dash.conf`, Docker) hoặc `app/dashboard_web.py` (Windows).
   Chỉ phục vụ đúng tên file hex và `/chart.umd.min.js`; mọi đường dẫn khác trả 404.
3. Cloudflare Tunnel đưa web dashboard ra Internet qua HTTPS; bot gửi link `DASHBOARD_BASE_URL/<tên>.html`.
4. File tự xoá sau `DASHBOARD_TTL_HOURS` (kiểm tra mỗi 5 phút); thư mục giới hạn 500 file / 200 MB.

Giới hạn: trang có sẵn tối đa 7 trang một link, 60.000 dòng mỗi dataset, 120.000 dòng cả link; tự khai báo tối đa 6 tab,
`DASHBOARD_MAX_CHARTS` biểu đồ mỗi tab, 10.000 dòng mỗi tab, 30.000 dòng cả link. Trang có CSP chặn gửi dữ liệu ra ngoài
(`connect-src 'none'`), `noindex`, `no-store`. Thiếu `chart.umd.min.js` thì biểu đồ tự chuyển thành bảng số.

---

## Báo cáo sáng

- Cấu hình thật ở `config/reports.local.yaml` (chứa Telegram ID, **không commit**, có trong `.gitignore`). `config/reports.yaml`
  trong git chỉ là mẫu (`managers: {}`): trên máy chủ chép thành `reports.local.yaml` rồi điền ID thật (phải là **số**).
  Có file `.local` thì bot đọc file đó (cần restart lần đầu tạo file); biến môi trường `REPORTS_CONFIG` (nếu đặt) được ưu tiên hơn cả.
- **Tự nạp lại trong vòng 1 phút** khi sửa. File sai thì giữ cấu hình cũ và ghi log.
- Chỉ người có tên trong mục `managers` (khoá là Telegram ID) **và** đang có role `boss` hoặc `manager` mới nhận.
  Tên mục vẫn là `managers` nhưng boss khai báo chung trong đó. Role được phép nhận nằm ở `REPORT_ROLES` trong
  `app/reports/subscriptions.py`. Người nhận phải đã `/start` bot.
- Mỗi người nhận có `send_time`, `sections`, `enabled` riêng; không khai báo thì dùng `default_send_time`, `default_sections`,
  `enabled` mặc định là `true`.

  ```yaml
  # config/reports.local.yaml
  managers:
    123456789:                 # Telegram ID (số, lấy bằng /myid)
      name: "Boss A"
      send_time: "07:00"
      sections: [kpi_summary, revenue_by_channel, target_vs_actual]
  ```

- Mục dùng được (mỗi mục là một file trong `app/agent/queries/`):

  | Mục | Nội dung |
  |---|---|
  | `kpi_summary` | Doanh thu, số đơn, AOV, số khách |
  | `revenue_by_day` | Doanh thu theo ngày |
  | `revenue_by_channel` | Doanh thu theo kênh |
  | `top_products` | Món bán chạy |
  | `bottom_products` | Món bán chậm (gồm món không bán được) |
  | `customers_new_vs_returning` | Khách mới / quay lại |
  | `target_vs_actual` | Thực tế so với mục tiêu: hôm qua + luỹ kế tháng. Mục tiêu khai báo trong `config/targets.yaml` (không cần bảng SQL) |

- Trạng thái đã gửi lưu ở `agent_state.report_state`: restart vẫn gửi bù, không gửi trùng trong ngày; bật lại muộn
  quá `max_delay_minutes` thì bỏ qua hôm đó. Mục vượt quyền bị bỏ khỏi báo cáo; một mục lỗi vẫn gửi phần còn lại.
- Nhận xét 2–3 câu do LLM viết (`commentary_enabled: true`, model `COMMENTARY_MODEL`, mặc định Haiku); nhận xét chứa
  số không có trong báo cáo sẽ bị bỏ.
- Sửa file trong `app/agent/queries/` thì phải **restart** (SQL được nạp một lần).

### Mục tiêu kinh doanh (`config/targets.yaml`)

Mục tiêu **không** lưu trong database: khai báo trong `config/targets.yaml`, sửa là tự nạp lại, không cần restart.
Cùng một file được dùng cho mục `target_vs_actual` của báo cáo sáng và cho câu hỏi về mục tiêu khi chat
(`app/agent/business_config.py`), nên số trong chat và báo cáo luôn khớp.

```yaml
defaults:
  month:                    # mục tiêu MỖI THÁNG (VND, đã gồm VAT); null = chưa đặt
    revenue: 300000000
    orders: 1500
    aov: null
    new_customers: null
    customers: null
overrides:                  # tháng có mục tiêu riêng, khoá "YYYY-MM" (để trong ngoặc kép)
  "2026-12":
    revenue: 500000000
```

- Mục tiêu tháng được chia đều theo ngày (`revenue`, `orders`, `new_customers`); `aov` giữ nguyên giá trị;
  `customers` chỉ có mục tiêu khi kỳ là đúng một tháng đầy đủ.
- Mục `target_vs_actual` hiện mỗi chỉ số `revenue`, `orders`, `aov` theo 2 mốc: **hôm qua** và **luỹ kế từ đầu tháng**,
  kèm phần còn thiếu so với mục tiêu cả tháng. Chỉ số chưa đặt mục tiêu thì không hiện; chưa đặt chỉ số nào thì
  mục này báo "Chưa đặt mục tiêu".
- Cờ `[CẢNH BÁO]` / `[NGHIÊM TRỌNG]` tính trên luỹ kế tháng, theo `achievement_vs_target` trong `config/thresholds.yaml`.
- Số thực tế lấy từ `app/agent/queries/target_vs_actual.sql`; tên cột phải trùng tên chỉ số trong `targets.yaml`.

---

## Tri thức nghiệp vụ và prompt

Prompt nằm ở `app/agent/prompts/`, tri thức ở `app/agent/knowledge/`. Tài liệu được ghép vào system prompt
(phần cố định được cache để rẻ hơn):

| Agent | Prompt | Tài liệu được nạp |
|---|---|---|
| analyst | `analyst.md` | `business_context.md`, `glossary.md` |
| coder | `coder.md` | `glossary.md`, `sql_examples.md`, `nvl_context.md`, mức hao hụt NVL cho phép. Câu có `ready_tool`: chỉ `glossary.md` + phần "Quy tắc bắt buộc" của `sql_examples.md` (+ `nvl_context.md` nếu là `nvl_report`) |
| chat (trả lời cuối) | `supervisor.md` | `business_context.md`, `glossary.md`, sự kiện trong kỳ (`calendar.yaml`) |
| nhận xét báo cáo | `report_commentary.md` | nội dung báo cáo |

- `glossary.md`: định nghĩa chỉ số (doanh thu = `final_amount` đã gồm VAT, khoá `-1`, kỳ trước...). Bot, `queries/`
  và dashboard phải cùng định nghĩa; đổi công thức thì đổi cả ba nơi.
- `business_context.md`: mục cuối `## Chưa rõ` **không** được nạp cho agent (bỏ cả mục; chữ "Chưa rõ" trong dòng
  bình thường vẫn giữ). Dòng chứa `[ĐIỀN` cũng bị bỏ.
- `nvl_context.md`: tri thức kho NVL (xem [Kho NVL](#kho-nvl)).
- `sql_examples.md`: mọi ví dụ (cả ví dụ `nvl`) phải qua `guard` và đúng quyền manager (`tests/test_knowledge.py` kiểm tra).
- `calendar.yaml`: ngày lễ, khuyến mãi, sự kiện để agent đọc biến động.

---

## Cài đặt

### Yêu cầu chung

- PostgreSQL có **2 database**:
  - database kinh doanh (mặc định `NynaGroup`), schema `dwh` và `nvl`, role chỉ-đọc `agent_readonly` (`SELECT` trên `dwh`
    và `nvl`, che cột cá nhân khách, **REVOKE** toàn bộ quyền trên `nvl_raw`);
  - database `agent_app`, schema `agent_state`, role có quyền tạo bảng (ví dụ `agent_checkpoint`). App tự tạo các bảng
    `users`, `chat_sessions`, checkpoint, `scope_grants`, `audit_log`, `report_state` khi khởi động.
- Telegram Bot Token ([@BotFather](https://t.me/BotFather)), Anthropic API key.
- Tên miền trên Cloudflare + Cloudflare Tunnel (để gửi link dashboard).
- `static/chart.umd.min.js` (Chart.js v4, bản đã ghim phiên bản): đã có sẵn trong repo.
- `config/users_seed.yaml` cho người dùng đầu tiên (chỉ nạp khi bảng `users` còn trống):

  ```yaml
  users:
    - telegram_id: 123456789     # lấy bằng /myid
      name: "Anh A"
      role: boss                 # boss | manager | staff
      level: owner               # owner (đúng 1 người) | admin | staff
  ```

### Chạy trên Windows Server (cách đang dùng)

Mỗi thành phần chạy thành một Windows Service bằng **WinSW**:

| Service | Lệnh | Địa chỉ |
|---|---|---|
| `NynaAgent` | `python run_windows.py agent` | `127.0.0.1:8080` (không mở ra ngoài) |
| `NynaDashboards` | `python run_windows.py dashboards` | `127.0.0.1:8081` |
| `Cloudflared` | bản cài Windows chính thức | hostname dashboard → `http://localhost:8081` |

> Phải chạy bằng `run_windows.py`, không gọi thẳng `uvicorn app.main:app`: trên Windows uvicorn dùng
> `ProactorEventLoop`, psycopg async không chạy được; `run_windows.py` ép `SelectorEventLoop`.
> Chạy `python run_windows.py` không kèm tham số chỉ in hướng dẫn rồi thoát, không phải lỗi.

**1. Cài phần mềm** (PowerShell Admin): Python 3.14 64-bit (*Install for all users*, *Add to PATH*), Git,
WinSW 2.12 (`WinSW-x64.exe`, ví dụ `C:\tools\WinSW-x64.exe`), cloudflared (`.msi`).

**2. Lấy code và môi trường**

```powershell
cd C:\
git clone https://github.com/NTThanh0405/AI_Agent_LangGraph_nyna.git nyna
cd C:\nyna
py -3.14 -m venv .venv
.venv\Scripts\python.exe -m pip install --upgrade pip
.venv\Scripts\python.exe -m pip install -r requirements.txt
mkdir data\dashboards, logs -Force
# tạo .env (UTF-8) và config\users_seed.yaml (static\chart.umd.min.js đã có trong repo)
notepad .env
```

Trên Windows: `DB_HOST=localhost`, `CHECKPOINT_DATABASE_URL` trỏ `localhost`, `DASHBOARD_DIR=data/dashboards`,
`DELIVERY_MODE=link`, không cần `CLOUDFLARE_TUNNEL_TOKEN` trong `.env`.

**3. Chạy thử bằng tay** (2 cửa sổ PowerShell, cả hai đã kích hoạt `.venv`)

```powershell
.venv\Scripts\python.exe run_windows.py agent         # cửa sổ 1, Ctrl+C để dừng
.venv\Scripts\python.exe run_windows.py dashboards    # cửa sổ 2
Invoke-RestMethod http://127.0.0.1:8080/api/v1/health
```

Nhắn `/start` cho bot từ tài khoản có trong `users_seed.yaml`. Chạy ổn rồi mới cài service.

**4. Cài Windows Service** (tự bật khi khởi động máy, tự khởi động lại khi chết)

```powershell
powershell -ExecutionPolicy Bypass -File deploy\windows\install-services.ps1 -WinSW C:\tools\WinSW-x64.exe
```

Cấu hình service ở `deploy\windows\winsw\NynaAgent.xml`, `NynaDashboards.xml`: chạy bằng `LocalService`,
khởi động lại sau 10/30/60 giây, log ở `logs\NynaAgent.out.log` / `.err.log` (xoay vòng > 10 MB).
PostgreSQL cùng máy thì bỏ comment dòng `<depend>` trong `NynaAgent.xml` trước khi cài.

**5. Cloudflare Tunnel**

```powershell
cloudflared.exe service install <TUNNEL_TOKEN>
```

Cloudflare Zero Trust → Networks → Tunnels → Public Hostname: hostname dashboard → `HTTP` → `localhost:8081`.
Hostname phải khớp `DASHBOARD_BASE_URL`.

**6. Healthcheck** (khởi động lại khi tiến trình còn sống nhưng treo)

```powershell
$a = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-NoProfile -ExecutionPolicy Bypass -File `"C:\nyna\deploy\windows\healthcheck.ps1`""
$t = New-ScheduledTaskTrigger -Once -At (Get-Date) -RepetitionInterval (New-TimeSpan -Minutes 5)
Register-ScheduledTask -TaskName "NynaAgentHealth" -Action $a -Trigger $t -User "SYSTEM" -RunLevel Highest
```

Không mở port 8080/8081 trên Windows Firewall (Cloudflare Tunnel kết nối ra ngoài). Tắt ngủ/hibernate và đặt
Windows Update khởi động lại ngoài giờ báo cáo sáng.

### Chạy bằng Docker (Linux)

`docker-compose.yml` gồm 3 container: `agent` (không mở port), `dashboards-web` (nginx), `cloudflared`.
Thư mục `config/` được mount chỉ-đọc, `static/` chứa `chart.umd.min.js`.

```bash
docker compose up -d --build
docker compose logs -f agent
```

> **Repo hiện chưa có `Dockerfile`** mà `docker-compose.yml` gọi `build: .`, nên cách này chưa chạy được cho tới khi
> thêm `Dockerfile` (chạy `uvicorn app.main:app --host 0.0.0.0 --port 8080`, user không phải root, thư mục làm việc `/code`).
> Với Docker: `DB_HOST=host.docker.internal`, `DASHBOARD_DIR=/data/dashboards`, cần `CLOUDFLARE_TUNNEL_TOKEN`,
> hostname Cloudflare trỏ `dashboards-web:80`.

---

## Biến môi trường

File `.env` ở thư mục gốc (UTF-8, không commit).

```env
# --- Bắt buộc ---
ANTHROPIC_API_KEY=
TELEGRAM_BOT_TOKEN=
DB_PASSWORD=                         # mật khẩu role agent_readonly
CHECKPOINT_DATABASE_URL=postgresql://agent_checkpoint:<mật khẩu>@localhost:5432/agent_app
                                     # thiếu thì app không khởi động (người dùng và phiên lưu ở đây)

# --- PostgreSQL kinh doanh ---
DB_HOST=localhost                    # Docker: host.docker.internal
DB_PORT=5432
DB_NAME=NynaGroup
DB_USER=agent_readonly
DB_SCHEMA=dwh
DB_POOL_MIN=1
DB_POOL_MAX=5
DB_STATEMENT_TIMEOUT_MS=15000
DB_MAX_ROWS=200

# --- LLM ---
# Model từng agent đặt trong config/agents.yaml; MODEL_NAME chỉ là mặc định chung.
MODEL_NAME=claude-sonnet-5-5
MAX_TOKENS=4096
LLM_TIMEOUT=60
GRAPH_MAX_STEPS=12
INVOKE_TIMEOUT_SECONDS=120           # tổng thời gian tối đa mỗi lượt hỏi
COMMENTARY_MODEL=claude-haiku-5-5    # nhận xét báo cáo sáng (đọc từ biến môi trường hệ thống)

# --- Dashboard ---
DELIVERY_MODE=link                   # BẮT BUỘC đặt link (mặc định "file" chưa được hỗ trợ)
DASHBOARD_BASE_URL=https://dashboard.example.com
DASHBOARD_DIR=data/dashboards        # Docker: /data/dashboards
DASHBOARD_STATIC_DIR=static          # chỉ dùng cho app/dashboard_web.py
DASHBOARD_TTL_HOURS=24
DASHBOARD_MAX_CHARTS=6
DASHBOARD_LOGO=                      # tuỳ chọn: đường dẫn file logo (png/jpg/webp/svg) hiện ở góc trang

# --- Phiên chat, giới hạn, vận hành ---
MAX_SESSIONS_PER_USER=5
SESSION_IDLE_DAYS=7
SESSION_MAX_DAYS=14
AUDIT_RETENTION_DAYS=180                 # giữ nhật ký lượt hỏi (câu hỏi, SQL, token, 👍/👎)
RATE_LIMIT_PER_MIN=5
RATE_LIMIT_PER_DAY=100
TIMEZONE=Asia/Ho_Chi_Minh
APP_ENV=production                   # development: bật /docs
LOG_LEVEL=INFO

# --- Chạy không Docker (run_windows.py) ---
APP_HOST=127.0.0.1
APP_PORT=8080
DASHBOARD_WEB_HOST=127.0.0.1
DASHBOARD_WEB_PORT=8081

# --- Google Sheet (khối ads, config/scopes.yaml) ---
ADS_SHEET_ID=                        # ID file sheet quảng cáo (kế hoạch + báo cáo Adsplus; phần giữa /d/ và /edit)
# GOOGLE_SA_KEY_FILE=C:\keys\nyna-sa.json   # chỉ khi chuyển sheet sang riêng tư (auth service_account)

# --- Đường dẫn cấu hình (tuỳ chọn, mặc định trong config/) ---
# AGENTS_CONFIG= SCOPES_CONFIG= REPORTS_CONFIG= TARGETS_CONFIG= THRESHOLDS_CONFIG=

# --- Chỉ dùng với Docker ---
CLOUDFLARE_TUNNEL_TOKEN=
CLOUDFLARED_IMAGE_TAG=latest         # nên ghim phiên bản đang chạy ổn
```

### File cấu hình

| File | Nội dung | Khi sửa |
|---|---|---|
| `config/agents.yaml` | Model, `effort`, `max_steps`, timeout, `max_tokens` từng agent; `coder.fast_model` / `fast_effort` (đường rẻ khi có `ready_tool`); `max_handoffs` | Restart |
| `config/scopes.yaml` | Khối dữ liệu, quyền mặc định theo role, connector API (Google Sheet `ads_sheet`; HTTP mẫu) | Restart |
| `config/ads_ucav.yaml`, `config/ads_mupi.yaml` | Báo cáo ads UCAV / MupiLand: cột, loại ads, nhóm nội dung, ngưỡng theo kênh, kế hoạch/ngày | Tự nạp |
| `config/ads_report.yaml` | Báo cáo chi phí Ads: cột, loại ads, page, nhóm nội dung, ngưỡng dự phòng, ngân sách / KPI tháng | Tự nạp |
| `config/reports.yaml` | Mẫu báo cáo sáng trong git (`managers: {}`) | — |
| `config/reports.local.yaml` | Báo cáo sáng thật: ai nhận (Telegram ID), mục nào, mấy giờ (không commit) | Tự nạp trong 1 phút (tạo lần đầu: restart) |
| `config/targets.yaml` | Mục tiêu kinh doanh theo tháng, dùng cho báo cáo sáng và chat (đang để `null`) | Tự nạp |
| `config/thresholds.yaml` | Ngưỡng gắn cờ biến động (đang để `null`); ngưỡng kho NVL: lệch giá mua (`nvl.purchase_price_change_pct`, đang 20), hao hụt cho phép (`nvl.usage_variance_allowed_pct`, đang 3) | Tự nạp |
| `config/users_seed.yaml` | Người dùng đầu tiên (không commit) | Chỉ nạp khi bảng `users` trống |
| `app/agent/queries/*.sql` | SQL báo cáo sáng, tool phân tích và `nvl_report` (`nvl_*.sql`) | Restart |
| `app/agent/knowledge/*`, `app/agent/prompts/*` | Tri thức và prompt | Restart |

---

## Vận hành

| Việc | Windows | Docker |
|---|---|---|
| Trạng thái | `Get-Service Nyna*, Cloudflared` | `docker compose ps` |
| Xem log | `Get-Content C:\nyna\logs\NynaAgent.err.log -Wait -Tail 50` | `docker compose logs -f agent` |
| Khởi động lại | `Restart-Service NynaAgent` | `docker compose restart agent` |
| Cập nhật code | `git pull` → `pip install -r requirements.txt` → `Restart-Service NynaAgent, NynaDashboards` | `git pull && docker compose up -d --build` |
| Gỡ service | `deploy\windows\uninstall-services.ps1` | `docker compose down` |

Health check: `GET /api/v1/health` (app sống), `/api/v1/health/db` (kết nối DB), `/api/v1/health/reports`
(vòng báo cáo còn chạy đều). Bot dừng vì lỗi không phục hồi (ví dụ token sai) thì cả tiến trình thoát để
WinSW/Docker khởi động lại.

### Nhật ký lượt hỏi và phản hồi 👍/👎

Mỗi lượt hỏi được ghi vào `agent_state.audit_log` (giữ `AUDIT_RETENTION_DAYS`, mặc định 180 ngày):

| Cột | Nội dung |
|---|---|
| `question`, `user_id`, `user_role`, `thread_id`, `status`, `duration_ms` | Câu hỏi, người hỏi, phiên, kết quả, thời gian chạy |
| `intent`, `period_start`, `period_end`, `ready_tool` | Analyst hiểu câu hỏi thế nào (kỳ do code tính) |
| `route` | Các node đã chạy, ví dụ `{supervisor,analyst,coder,supervisor,chat}` |
| `tool_calls` (jsonb), `sql_executed` | Tool Coder đã gọi (tham số, có lỗi không) và SQL tự viết |
| `models`, `llm_calls`, `input_tokens`, `output_tokens`, `cache_read_tokens`, `cache_write_tokens` | Model và token đã dùng (`input_tokens` đã gồm token cache) |
| `feedback`, `feedback_at` | 👍 = 1, 👎 = -1 do chính người hỏi bấm dưới câu trả lời |

Không lưu câu trả lời hay bảng số liệu. Nút 👍/👎 chỉ hiện dưới câu trả lời có dùng dữ liệu (không hiện với
câu chào hỏi, câu lỗi). Bảng chứa câu hỏi của nhân viên kèm Telegram ID: chỉ người quản trị DB nên được đọc,
và nên báo trước cho người dùng rằng bot lưu lại câu hỏi.

Truy vấn hay dùng để tìm câu nên viết sẵn SQL:

```sql
-- câu tốn token nhất 30 ngày qua
SELECT created_at, question, intent, ready_tool, input_tokens, output_tokens, route
FROM agent_state.audit_log
WHERE status = 'ok' AND created_at > now() - interval '30 days'
ORDER BY input_tokens DESC NULLS LAST LIMIT 50;

-- câu bị chấm 👎
SELECT created_at, question, intent, tool_calls, sql_executed
FROM agent_state.audit_log WHERE feedback = -1 ORDER BY created_at DESC;

-- câu hỏi lặp lại nhiều nhất
SELECT lower(question) AS q, count(*), avg(input_tokens)::int AS tb_token
FROM agent_state.audit_log WHERE status = 'ok'
GROUP BY 1 ORDER BY 2 DESC LIMIT 50;
```

---

## Kiểm thử và đánh giá

```bash
pip install -r requirements-dev.txt
pytest
# test nạp app.config cần ANTHROPIC_API_KEY, TELEGRAM_BOT_TOKEN, DB_PASSWORD (giá trị giả cũng được)
```

| Test | Kiểm tra |
|---|---|
| `test_guard.py` | SQL tấn công, schema mặc định, chỉ cho SELECT |
| `test_permissions.py`, `test_scopes.py` | Quyền theo role và khối dữ liệu |
| `test_sheet_tools.py`, `test_api_tools.py` | Tool đọc Google Sheet (lọc, cộng, cache, quyền, service account) và tool gọi API HTTP; không gọi mạng thật |
| `test_ads_house.py` | Ads UCAV / MupiLand: nhận nhãn và hỏi lại, cấu hình, payload, báo cáo chữ, JS của dashboard chạy bằng node |
| `test_ads.py` | Chi phí Ads: cấu hình, đọc tab Adsplus (ngày trùng, năm, 2 dòng tiêu đề, click ước tính), ngưỡng, chỉ số + cảnh báo so với số mẫu của Marketing, báo cáo chữ, dashboard `chi_phi_ads`, đường tắt |
| `test_nvl_access.py` | Chặn `nvl_raw` (guard + quyền), quyền khối `nvl`, `list_tables`, tool `nvl_report`, coder nhận `nvl_context.md` |
| `test_boss_manager_commands.py` | Lệnh quản trị, `/capquyen`, `/thuhoi`, `/quyen` |
| `test_periods.py` | "Tuần này/tháng này" ở các ngày biên |
| `test_graph_flow.py` | Đường đi trong graph (LLM giả) |
| `test_clarify.py` | Hỏi lại khi câu hỏi mơ hồ: gửi câu hỏi lại rồi dừng, lượt sau không hỏi lại nữa (LLM giả) |
| `test_knowledge.py` | Tài liệu nạp đúng; mọi ví dụ SQL qua guard và đúng quyền |
| `test_reports.py`, `test_report_commands.py`, `test_report_queries.py` | Báo cáo sáng: cấu hình, đúng giờ, không trùng, SQL hợp lệ, boss/manager nhận báo cáo, mục tiêu từ `targets.yaml` |
| `test_reports_local_config.py` | `reports.local.yaml` được ưu tiên; `reports.yaml` mẫu luôn đọc được |
| `test_dashboard_pages.py` | `create_dashboard` theo trang có sẵn và tự khai báo (pool giả, SQL vẫn qua guard + quyền thật) |
| `test_dashboard_node.py` | Node `dashboard` không gọi LLM: đường tắt `/dashboard`, chỉ Analyst cho dashboard theo trang, câu hỏi kèm biểu đồ, yêu cầu không khớp trang |
| `test_dashboard_web.py` | Web dashboard chỉ phục vụ đúng file |
| `test_business_config.py`, `test_analysis_tools.py` | Mục tiêu, ngưỡng, tool phân tích |
| `test_coder_tools.py` | Coder được gắn tool phân tích/tri thức; "cùng kỳ ..." không bị đoán thành cả năm |
| `test_agents_config.py` | Đọc `config/agents.yaml` (effort, `fast_model`) |
| `test_reviewer.py` | Reviewer: kiểm tra số bằng code, chạy trong graph với LLM giả |
| `test_turn_trace.py` | Nhật ký lượt hỏi: route, tool/SQL, token; ghi `audit_log`; nút 👍/👎 chỉ người hỏi chấm được |
| `check_report_permissions.py` | Script (không phải test): mục báo cáo nào bị chặn quyền với một role (mặc định `manager`, ví dụ `... boss`) |

**Đánh giá chất lượng trả lời** (gọi Claude và DB thật, **tốn chi phí**, không chạy trong `pytest`):

```bash
python tests/eval/run_eval.py --dry-run        # chỉ kiểm tra questions.yaml, không tốn tiền
python tests/eval/run_eval.py --tag smoke      # nhóm câu nhanh
python tests/eval/run_eval.py --compare --judge
```

Chấm đúng/sai so với số liệu từ `queries/`, đúng đường đi trong graph, chi phí token và độ trễ.

---

## Xử lý sự cố

| Triệu chứng | Nguyên nhân / cách xử lý |
|---|---|
| `Cách dùng: python run_windows.py [agent\|dashboards]` | Không phải lỗi: chạy kèm tham số `agent` hoặc `dashboards` |
| App không khởi động, thiếu `CHECKPOINT_DATABASE_URL` | Biến bắt buộc: người dùng và phiên lưu trong `agent_app` |
| `DELIVERY_MODE=link cần đặt DASHBOARD_BASE_URL` | Đặt `DASHBOARD_BASE_URL` khớp hostname Cloudflare |
| Bot không phản hồi | Sai `TELEGRAM_BOT_TOKEN`, hoặc Telegram ID chưa có trong `users` (nhắn `/myid`, nhờ admin `/adduser`) |
| Telegram báo 409 khi polling | Có tiến trình khác dùng cùng token (chạy 2 bản agent, hoặc còn bản Docker cũ) |
| psycopg lỗi về event loop trên Windows | Đang chạy thẳng `uvicorn`; phải chạy `python run_windows.py agent` |
| "Không có quyền truy cập..." | Bảng ngoài `dwh`/`nvl`, hoặc staff chưa được `/capquyen <id> coffee` (bán hàng) / `/capquyen <id> nvl` (kho) |
| "Không được truy cập schema 'nvl_raw'" | Đúng thiết kế: `nvl_raw` bị chặn với mọi người, dùng bảng đã làm sạch trong `nvl` |
| "Không đọc được Google Sheet ... không còn đọc được qua link công khai" | Chủ sheet đã tắt chia sẻ link: bật lại, hoặc chuyển sang service account (xem [Google Sheet](#google-sheet-khối-ads)) |
| "... chưa được cấu hình (ADS_SHEET_ID trống)" | Thiếu `ADS_SHEET_ID` trong `.env` của máy chạy bot; thêm rồi restart |
| Bot từ chối câu hỏi kho NVL dù là boss/manager | Chưa restart agent sau khi cập nhật `config/scopes.yaml` (khối `nvl`) |
| Truy vấn bị huỷ vì quá lâu | Thu hẹp kỳ; hoặc tăng `DB_STATEMENT_TIMEOUT_MS` có cân nhắc. Nên có index trên `fact_sales(tran_date)` |
| Log báo `managers.xx: khoá phải là Telegram ID dạng số` | Khoá manager phải là số. Đừng che ID trong `reports.yaml`; ghi ID thật vào `config/reports.local.yaml` (không commit) |
| Báo cáo sáng không gửi / thiếu mục | Người nhận chưa có trong `reports.local.yaml`, không có role `boss`/`manager`, hoặc chưa `/start` bot; quá `max_delay_minutes`; mục `target_vs_actual` báo "chưa đặt mục tiêu" nếu `targets.yaml` còn trống. Xem `/api/v1/health/reports` |
| Dashboard mở ra không có biểu đồ (chỉ bảng số) | Thiếu `static/chart.umd.min.js` |
| Link dashboard 404 | Hết hạn (`DASHBOARD_TTL_HOURS`), hoặc hostname Cloudflare chưa trỏ đúng web dashboard |
| VS Code báo "unusual line terminators" ở `dashboard_template.py` | Bấm **Ignore**, không bấm Remove (bản hiện tại đã dùng `\u2028` dạng ASCII) |
| "Câu hỏi quá phức tạp" / "xử lý quá lâu" | Vượt `max_handoffs`/`max_steps` hoặc `INVOKE_TIMEOUT_SECONDS`; chia nhỏ câu hỏi |

---

## Trạng thái và việc còn dở

Đã chạy:

- [x] Bot Telegram: polling, allowlist trong DB, phiên chat, lệnh quản trị, rate limit, audit
- [x] Graph v2: supervisor (luật) + analyst + coder + dashboard (code, không LLM) + chat, cấu hình model từng agent
- [x] Phân quyền role + khối dữ liệu (`coffee`, `nvl`), cấp quyền cho staff bằng lệnh; chặn cứng `nvl_raw`
- [x] Khối `ads`: đọc trực tiếp Google Sheet kế hoạch quảng cáo (`read_google_sheet`)
- [x] Chi phí Ads: tool `ads_performance` + dashboard `chi_phi_ads` từ các tab báo cáo Adsplus (đã đọc sheet thật)
- [x] Kho NVL: tri thức `nvl_context.md` cho coder, tool `nvl_report` (7 file SQL), `list_tables` thấy schema `nvl`
- [x] Báo cáo sáng cho boss và manager + `/reply`, đường tắt "báo cáo hôm nay"; so với mục tiêu từ `targets.yaml`
- [x] Dashboard: template + 8 trang có sẵn (gồm trang Kho NVL) + chế độ tự khai báo, gửi link qua Cloudflare Tunnel; chạy 24/7 bằng Windows Service
- [x] Tri thức nghiệp vụ và prompt nạp vào từng agent; bộ eval chất lượng

Còn dở hoặc chưa nối:

- [ ] Khối house/misa/base qua API HTTP: tool `call_business_api` đã có, còn chờ API thật để khai báo connector.
- [ ] Tool Google Sheet (`read_google_sheet`) đã chạy với sheet thật ở chế độ công khai; chế độ service account mới
      kiểm bằng test giả (chưa thử với khoá thật).
- [ ] Ads / Doanh thu: `ads_revenue_by_month.sql` mới kiểm qua `guard`; chưa chốt doanh thu gồm VAT hay thuần, có cộng
      phí Adsplus không. `monthly_kpi` trong `ads_report.yaml` mới có tháng 12/2026.
- [ ] 7 file `nvl_*.sql` mới kiểm qua `guard`, **chưa chạy trên DB thật**.
- [ ] Tỉ lệ chi phí NVL / doanh thu (food cost %) chưa chốt công thức.
- [ ] `targets.yaml` và các ngưỡng cờ của `thresholds.yaml` còn để trống (chủ doanh nghiệp điền mục tiêu tháng).
- [ ] `DELIVERY_MODE=file` (gửi file HTML qua Telegram) chưa được nối; dùng `link`.
- [ ] `Dockerfile` chưa có trong repo.
- [ ] Các giả định dữ liệu cần chủ doanh nghiệp xác nhận: mục "Chưa rõ" cuối `app/agent/knowledge/business_context.md`.

---

## Công nghệ

Python 3.14 · FastAPI · LangGraph · LangChain · Claude (Anthropic) · aiogram 3 · psycopg 3 · sqlglot · PostgreSQL ·
Chart.js · Cloudflare Tunnel · Windows Service (WinSW) hoặc Docker (nginx)