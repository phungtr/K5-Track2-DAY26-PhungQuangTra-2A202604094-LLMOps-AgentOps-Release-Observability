# Báo cáo cá nhân · Day26 Release gate — PhungQuangTra-2A202604094

> Mọi nhận định dưới đây dẫn bằng chứng từ chính các lần chạy của tôi: trace id, version/digest, metric trong report (`submission/reports/`), log (`submission/evidence/`) và dòng audit (`release/audit_log.jsonl`). Không có key hay dữ liệu cá nhân thật.

## 1. Thông tin

- Họ tên: Phung Quang Tra
- MSSV (trùng `student.yaml`): 2A202604094
- Email: <!-- TODO: điền email học viên -->
- Link repository: https://github.com/phungtr/K5-Track2-DAY26-PhungQuangTra-2A202604094-LLMOps-AgentOps-Release-Observability
- Dataset version (in ra khi chạy `eval`): `ds-afb371d29d` (bộ 20 ticket chính, 12 ticket cần tra cứu đơn); dữ liệu cao điểm `ds-86594b134a`
- Hệ điều hành / Python: Windows 11 Home (10.0.26300) / Python 3.12.10 (venv), google-adk 2.16.1, langfuse 4.18.0. CI: ubuntu-latest / Python 3.11.

## 2. CP1 — Trace agent ADK

Log chạy: [cp1-run.log](../../submission/evidence/cp1-run.log). Script chạy hết và in `Scored trace_id: a767e9faa8d6e0d78225b80803c0d58b`.

| Example | Trace id | Điều thấy trên Langfuse | Ảnh |
|---|---|---|---|
| 1 — tool call | `57f67d3deba8abb95b4d8a1b84311a05` | `invocation [hello_app]` → `agent_run [hello_agent]` → `call_llm` → **TOOL `say_hello`** → `call_llm`; agent trả lời "Hello Langfuse 👋" lấy từ tool | [cp1-trace-example1.png](../../submission/evidence/cp1-trace-example1.png) |
| 2 — tên/tag/metadata | `73e63b43521b45dbd607018729112e99` | name `hello-agent-request`, tags `google-adk`, `cookbook`, metadata `example = named-trace` | [cp1-trace-named.png](../../submission/evidence/cp1-trace-named.png) |
| 3 — pipeline | `7274c467986af5e3afa835ab165d8e26` | `research-pipeline` → `invoke_workflow research_pipeline` → `agent_run [researcher]` (call_llm) → `agent_run [writer]` (call_llm), tổng 1 364 token. `writer` tóm tắt đúng 2 ý `researcher` tìm được (open-source LLM engineering platform; tích hợp LangChain/LlamaIndex/OpenAI, đo latency/cost/token) nhờ `output_key="research_facts"` + placeholder `{research_facts}` | [cp1-trace-pipeline.png](../../submission/evidence/cp1-trace-pipeline.png) |
| 4 — score | `a767e9faa8d6e0d78225b80803c0d58b` | trace `adk-request` (trace id tạo trước bằng `Langfuse.create_trace_id()`), score `user-feedback = 1`, NUMERIC, comment "The answer was helpful.", subject = trace `a767e9fa…` | [cp1-trace-score.png](../../submission/evidence/cp1-trace-score.png) |

**Vì sao Example 2 phải dùng `run_async()`:**

- `propagate_attributes(trace_name, tags, metadata)` không gắn trực tiếp vào một span cụ thể. Nó ghi các giá trị vào **OpenTelemetry context**, thực chất là `contextvars` của Python. Mọi span tạo ra *bên trong context đó* (invocation, agent_run, call_llm, tool) mới mang các attribute này.
- `runner.run_async()` chạy agent ngay trong event loop và task hiện tại, nên span của ADK được tạo trong cùng context với `with propagate_attributes(...)`. Kết quả là trace `73e63b43…` có đủ tên, tag và metadata. Example 1 (`run()`, không có `propagate_attributes`) chỉ mang tên mặc định `invocation [hello_app]` và không có tag.
- `runner.run()` là wrapper đồng bộ: nó mở **thread mới** và `asyncio.run(...)` một event loop mới trong thread đó. Thread mới khởi đầu với contextvars rỗng, nên span không thấy context của `propagate_attributes`: trace mất tên, tag, metadata hoặc bị tách thành trace rời. Đây là lý do cookbook bắt buộc dùng `run_async()`.
- **Kiểm chứng trên phiên bản của tôi:** google-adk 2.16.1 đã vá `Runner.run()` để chạy thread qua `contextvars.copy_context().run(...)` (comment trong `google/adk/runners.py`: "A new thread starts with empty contextvars. Run it in a copy of the caller's…"). Tôi thử gọi `run()` bên trong `propagate_attributes(trace_name="exp-run-sync", …)`. Trace `e64cb82595f989485bbfd16e30072c17` vẫn giữ tên và tag. Tôi vẫn chọn `run_async()` vì:
  1. Đúng với mọi phiên bản ADK.
  2. `copy_context()` chỉ là bản chụp lúc thread khởi động, nên thay đổi context sau đó không truyền sang.
  3. Docstring của ADK ghi `run()` "chỉ cho local testing".
  4. Trong server async (FastAPI…), `run()` chặn event loop.

## 3. CP2 — Release unit và baseline

- **Digest của v1:** `sha256:417e8368e80dc27a` (log [cp2-init-baseline.log](../../submission/evidence/cp2-init-baseline.log); `release/registry.json`: v1, `langfuse_version: 1`, nhãn `production → 1`).
- **Trường nào nằm trong digest, trường nào không, vì sao:**
  - **Có:** `model`, `params`, `prompt`, `tools`. Đây là những thứ quyết định hành vi; đổi bất kỳ giá trị nào (kể cả temperature 0.2 → 0.3) phải ra version khác thì mới biết chính xác production đang chạy gì.
  - **Không:** `name`, `description`, `commit_message`. Đây là mô tả; sửa lời mô tả không đổi hành vi nên không được sinh version mới.
  - **Cách tính:** chuẩn hóa phần pinned thành JSON với `sort_keys=True` ở mọi cấp và `separators` cố định, rồi SHA-256 và lấy 16 hex đầu. Digest không phụ thuộc thứ tự key trong YAML hay kiểu xuống dòng. Tôi đã kiểm: file v1 dạng CRLF (Windows, `core.autocrlf`) và LF (bản CI Linux checkout) cùng ra `417e8368…`. Điều này quan trọng vì CI so digest file với digest trong registry.
- **Metric baseline v1** (report `eval-v1-417e8368.json`, run `eval-main-c15bb27f`, trace version `v1-417e8368`):

| score | category | priority | escalate | json_valid | tool_error | p95 | cost/item |
|---|---|---|---|---|---|---|---|
| 75.0% | 95.0% | 70.0% | **60.0%** | 100% | 0% (0/12 lookup) | 1 073.6 ms | $0.000064 |

- **Field yếu nhất: `escalate` (60%, sai 8/20).** Các lỗi không đi theo một hướng:
  - 6 ca escalate thừa (gold P2/P3, `escalate=false` nhưng output `true`): T004, T008, T036, T040, T044, T056.
  - 2 ca bỏ sót P1 (gold `true`, output `false`): T012, T019.
  - Nguyên nhân: prompt v1 chỉ ghi "escalate là true hoặc false", không có luật escalate (và cũng không có luật priority, nên priority chỉ đạt 70%).
  - Trên Langfuse tôi lọc **Version = `v1-417e8368`** để xem đúng 20 trace của bundle v1 ([cp2-langfuse-filter-v1.png](../../submission/evidence/cp2-langfuse-filter-v1.png)). Hai trace minh họa:
    1. `aeddab21ff45187a26fd8325968eef35`, ticket **T044**: "chờ đơn LX471238 (tủ lạnh mini) đã quá hạn **1 ngày**… khách VIP". Gold `P3 / escalate=false`. Output `{"priority": "P3", "escalate": true}`. Output tự mâu thuẫn: tự xếp mức thấp nhất mà vẫn chuyển cấp, nên đây là báo động giả làm tốn người trực.
    2. `5413bfcdfdbba0580f80df1dccc683e0`, ticket **T019**: "màn hình 27 inch… bị ướt và hỏng mạch, trị giá **11.500.000 đồng**, cần xử lý gấp". Gold `P1 / escalate=true`. Output `{"priority": "P2", "escalate": false}`. Bỏ sót ca nghiêm trọng, đúng loại lỗi đắt nhất.
- **Điều gì xảy ra khi sửa `v1.yaml` sau khi đã đăng ký** (log [cp2-edit-registered-v1.log](../../submission/evidence/cp2-edit-registered-v1.log)): tôi đổi temperature 0.2 → 0.3 rồi chạy `eval --label production`. CLI dừng với exit 1: "digest sha256:f749318531a3be89 khác sha256:417e8368e80dc27a trong registry. Version là bất biến…". Sau đó tôi hoàn tác bằng `git checkout`.
  - Như vậy là đúng vì version là một lời hứa "v1 = đúng nội dung này". Nếu sửa tại chỗ, "v1" mang hai nghĩa: trace và audit cũ ghi `v1-417e8368` nhưng file đã khác, và rollback về v1 sẽ không khôi phục đúng thứ từng chạy. Muốn thay đổi thì tạo bundle mới, có digest mới và version mới. Chỉ nhãn `production` là di động.

## 4. CP3 — Eval gate

- **Lần INCONCLUSIVE** (log [cp3-gate-inconclusive.txt](../../submission/evidence/cp3-gate-inconclusive.txt), report `gate-cp3-inconclusive.json`):
  - Lệnh: `eval --bundle release/bundles/v1.yaml --limit 10 --out submission/reports/eval-v1-limit10.json`, rồi `gate --baseline eval-v1-417e8368.json --candidate eval-v1-limit10.json`.
  - Kết quả: **INCONCLUSIVE**, exit 2. Lý do: `candidate: n = 10 < min_samples 15`.
  - Chú ý: score 10 ticket là 73.3%, chỉ "tụt" 1.7 điểm. Nếu nhìn mỗi điểm thì có vẻ qua, nhưng priority trên 10 ticket là 60% so với 70% trên 20 ticket. Mẫu nhỏ dao động quá mạnh (1 ticket = 10 điểm %) để kết luận.
- **Lần thử với bundle `scratch/`** (log [cp3-gate-scratch.txt](../../submission/evidence/cp3-gate-scratch.txt), report `gate-cp3-scratch-temp.json`):
  - `scratch/v1-temp.yaml` là v1 chỉ đổi `temperature` 0.2 → 0.5 (`diff`: chỉ `params` khác; digest `594ca56e14ea33a1`).
  - Kết quả: **FAIL**, exit 1:

| check | giá trị | ngưỡng | |
|---|---|---|---|
| json_valid_rate | 1.0000 | ≥ 0.95 | OK |
| tool_error_rate | 0.0000 | ≤ 0.05 | OK |
| **score_drop** | **0.0333** (75.0% → 71.7%) | ≤ 0.02 | **X** |
| p95_latency_ratio | 1.0086 | ≤ 1.3 | OK |
| cost_ratio | 1.0000 | ≤ 2.0 | OK |

  - Temperature cao hơn làm category tụt 95 → 90% và escalate tụt 60 → 55%. JSON, tool, latency, cost không đổi. Chỉ check so với baseline bắt được bản này.
- **INCONCLUSIVE khác FAIL thế nào, vì sao không được coi là PASS:**
  - FAIL nghĩa là *đủ bằng chứng* và bằng chứng cho thấy candidate tệ hơn, nên chặn và sửa bundle.
  - INCONCLUSIVE nghĩa là *chưa đủ bằng chứng* để kết luận gì: n < 15, judge chấm < 90%, thiếu metric, hoặc baseline p95/cost = 0 nên không tính được tỉ lệ. Khi đó tạm dừng (`paused`), chạy lại đủ mẫu hoặc chờ judge.
  - Không được coi là PASS vì "không thấy lỗi" ≠ "đã chứng minh tốt". Nếu INCONCLUSIVE được tính là PASS thì chỉ cần eval ít ticket hoặc để judge timeout là lách được gate. Gate của tôi vì vậy kiểm bằng chứng **trước** và INCONCLUSIVE được ưu tiên hơn FAIL.
- **Vì sao `score_drop` so với baseline:**
  - Ngưỡng tuyệt đối (ví dụ score ≥ 70%) vẫn cho `v1-temp` 71.7% đi qua, dù người dùng sẽ nhận bản tệ hơn production hiện tại 3.3 điểm. So với baseline trả lời đúng câu hỏi "có làm tệ hơn cái đang chạy không".
  - Baseline và candidate chạy trên **cùng bộ ticket cùng lúc** nên triệt tiêu độ khó của dữ liệu. Ở B2, cùng bundle v1 đạt 75.0% trên dữ liệu thường nhưng 78.3% trên dữ liệu cao điểm. Con số tuyệt đối đổi theo dữ liệu, không chỉ theo bundle.

## 5. CP4 — Candidate và phát hành

<!-- TODO: điền sau khi chạy release paused/promoted và tạo PR v2 -->

- **Bạn sửa gì trong `v2.yaml`, nhắm vào điểm yếu nào ở CP2:**
- **Metric v1 → v2:**

| Metric | v1 | v2 |
|---|---|---|
| score | | |
| category / priority / escalate | | |
| p95 latency | | |
| cost / item | | |

- **Đánh đổi cost/latency so với giới hạn trong policy:**
- **Release `paused` (judge-timeout) và `promoted`:**
- **Link PR có check `eval-gate` xanh:**
- **So sánh trace v1 và v2 trên cùng một ticket:**

## 6. CP5 — Báo cáo sự cố hotfix

<!-- TODO: điền sau khi chạy make-fault → blocked → override → eval → rollback -->

- **Timeline:**
- **Thay đổi trong hotfix:**
- **Nguyên nhân gốc và chuỗi bằng chứng:**
- **Nếu policy chỉ có ngưỡng tuyệt đối:**
- **Override:**
- **Rollback:**
- **Phòng ngừa:**
- **Link PR có check `eval-gate` đỏ:**

## 7. Bonus

- **B1 — Canary:**
  - `tests/test_my_canary.py` có 4 test:
    1. Tăng 5% → 25% → 50%: session có bucket trong [5, 25) đã vào stable thì giữ stable tới khi đóng; mở lại mới áp tỉ lệ mới.
    2. Giảm tỉ lệ (không abort): session canary không bị cắt ngang.
    3. `abort()` trả về đúng danh sách session canary đã sắp xếp để drain. Session canary đang mở giữ bundle tới khi drain, mọi session mới đi stable, và `set_percent` sau abort không mở lại canary.
    4. 200 session qua 5 lần đổi tỉ lệ vẫn giữ nguyên cohort.
  - Tôi kiểm tra test có ý nghĩa bằng cách bỏ 2 dòng "đã gán thì trả lại cohort cũ" trong `assign` (tức là bốc thăm lại mỗi lượt): cả 4 test đều FAIL.
  - **Vì sao hash ổn định theo session_id chưa đủ:** hash chỉ cho bucket `b` cố định. Quyết định `b < canary_percent` vẫn phụ thuộc tỉ lệ *tại lượt đó*. Khi tăng 5% → 25%, mọi session có 5 ≤ b < 25 đang ở stable sẽ nhảy sang canary giữa hội thoại: một ticket được xử lý bởi hai bundle khác prompt/tool schema, câu trả lời mâu thuẫn, và metric bị tính nhầm cohort. Phải **lưu cohort lúc session bắt đầu** và chỉ áp tỉ lệ mới cho session mới. Khi abort, session canary được drain có kiểm soát thay vì đổi bundle giữa chừng.
- **B2 — Drift** (log [b2-drift.txt](../../submission/evidence/b2-drift.txt), report `eval-v1-peak.json`):
  - Phân phối category của bộ ticket của tôi so với dữ liệu cao điểm: giao_tre 40.0% → 57.5%, hang_hong 25.0% → 5.0%, sai_dia_chi 20.0% → 17.5%, hoan_tien 10.0% → 10.0%, khac 5.0% → 10.0%. **PSI = 0.4234 → `drift`** (> 0.2).
  - Production v1 (bundle **không đổi**, cùng digest `417e8368`) trên dữ liệu cao điểm `ds-86594b134a`:

| Metric | thường (`ds-afb371d29d`) | cao điểm (`ds-86594b134a`) |
|---|---|---|
| score | 75.0% | 78.3% |
| category / priority / escalate | 95 / 70 / 60% | 90 / 75 / 70% |
| json_valid | 100% | **95%** (chạm đúng ngưỡng 0.95) |
| p95 / cost | 1 073.6 ms / $0.000064 | 1 070.1 ms / $0.000065 |

  - **Diễn giải:** drift làm metric production đổi dù bundle không đổi, theo cả hai chiều. Score *tăng* 3.3 điểm vì mùa cao điểm có ít `hang_hong` hơn (5% so với 25%), đúng nhóm v1 hay bỏ sót P1. Nhưng `json_valid` *giảm* về sát ngưỡng chặn. Nghĩa là drift có thể **che** một regression (score đẹp lên) hoặc tạo regression giả.
  - **Đề xuất cảnh báo để không báo động giả:**
    1. Tính PSI trên cửa sổ trượt có cỡ mẫu tối thiểu (ví dụ ≥ 200 ticket/cửa sổ). Với n = 20 như lab, một ticket là 5 điểm % nên PSI rất nhiễu.
    2. `watch` khi PSI > 0.1 trong 2 cửa sổ liên tiếp. Cảnh báo khi PSI > 0.25 *và* có metric chất lượng xấu đi (json_valid < 0.97 hoặc escalate_acc giảm > 5 điểm), không cảnh báo chỉ vì PSI.
    3. Mùa cao điểm là drift *dự đoán được*: so với baseline của mùa cao điểm năm trước, và chạy lại baseline trên dữ liệu mới trước khi dùng gate cho release trong mùa đó.

## 8. Khó khăn và cách xử lý

- **Langfuse Cloud đã gỡ API v3:** đọc trace bằng `api.trace.list()` trả HTTP 410 `LANGFUSE_V3_API_REMOVED` ("GET /api/public/traces… removed on 2026-11-16"). Tôi chuyển sang `GET /api/public/v2/observations` (nhóm trường `trace_context` để lấy tên trace và tags) và `scores_v3` để xác minh score. Lab không bị ảnh hưởng vì ghi trace qua OTel vẫn chạy.
- **Ghi đè report:** `eval --label production --dataset peak` mặc định ghi vào `eval-v1-417e8368.json`, trùng tên report baseline CP2 (tên file không chứa dataset). Tôi dùng `--out submission/reports/eval-v1-peak.json`. Tương tự `--out eval-v1-limit10.json` cho lần `--limit 10`.
- **CRLF trên Windows:** `core.autocrlf=true` làm file YAML trong working tree có CRLF. Tôi kiểm tra digest v1 CRLF và LF trùng nhau (YAML chuẩn hóa xuống dòng, digest tính trên nội dung đã parse), nên CI Linux không báo "bundle đã bị sửa".
- **Không có `gh` CLI:** push branch bằng git và mở Pull Request trên giao diện web GitHub.
- **Public key Langfuse** mới không có tiền tố `pk-lf-` như `.env.example`, nhưng `auth_check()` vẫn trả `True`.

## 9. Tự đánh giá

<!-- TODO: điền sau khi hoàn tất CP4–CP5 -->

- Điểm tự chấm theo `RUBRIC.md` (C1–C6, bonus):
- Điều bạn học được nhiều nhất:

## 10. Tài liệu tham khảo

- Tài liệu đã dùng:
  - Bài giảng Day26 — LLMOps & AgentOps (AI Thực Chiến, VinUni, cohort 5): <https://aithucchien.vinuni.edu.vn/path-player?courseid=ai20k-cohort-5-l34-t2&unit=6b08159a44588ef02e05f1d0>
  - Langfuse Cookbook "Observability for Google ADK" (link trong `src/part1_adk_tracing.py`).
  - Langfuse docs — Deprecated API migration (traces → `/api/public/v2/observations`): <https://langfuse.com/faq/all/deprecated-api-migration#traces>
  - Mã nguồn google-adk 2.16.1 (`google/adk/runners.py`, `google/adk/workflow/_graph.py`) để xác định cú pháp `Workflow(edges=...)` và hành vi `Runner.run()`.
- Công cụ AI đã dùng, dùng cho phần nào: Claude Code (Claude Opus) — đọc đề, gợi ý cài đặt các TODO (`compute_digest`, `decide`, `decide_and_record`, CP1, bonus), viết test biên, phân tích dữ liệu ticket để thiết kế luật trong `v2.yaml`, soạn nháp báo cáo. Tôi tự chạy lại mọi lệnh, đối chiếu số liệu với report/trace của mình và chịu trách nhiệm với nội dung nộp.
