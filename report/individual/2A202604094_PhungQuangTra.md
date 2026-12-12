# Báo cáo cá nhân · Day26 Release gate — PhungQuangTra-2A202604094

> Mọi nhận định dưới đây dẫn bằng chứng từ chính các lần chạy của tôi: trace id, version/digest, metric trong report (`submission/reports/`), log (`submission/evidence/`) và dòng audit (`release/audit_log.jsonl`). Không có key hay dữ liệu cá nhân thật.

## 1. Thông tin

- Họ tên: Phùng Quang Trà
- MSSV (trùng `student.yaml`): 2A202604094
- Email: 26ai.trapq@vinuni.edu.vn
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
  - Trên Langfuse tôi lọc **Version = `v1-417e8368`** và Trace Name = `triage:eval-main` ([cp2-langfuse-filter-v1.png](../../submission/evidence/cp2-langfuse-filter-v1.png)). Ra 30 trace của bundle v1: 20 trace của lần eval baseline (`eval-main-c15bb27f`, 16:09:21) và 10 trace của lần chạy thử `--limit 10` (`eval-main-a17b26b6`, 16:09:49). Các version khác (v3, cand-…) bị loại hết dù cùng Trace Name. Hai trace minh họa:
    1. `aeddab21ff45187a26fd8325968eef35`, ticket **T044**: "chờ đơn LX471238 (tủ lạnh mini) đã quá hạn **1 ngày**… khách VIP". Gold `P3 / escalate=false`. Output `{"priority": "P3", "escalate": true}`. Output tự mâu thuẫn: tự xếp mức thấp nhất mà vẫn chuyển cấp, nên đây là báo động giả làm tốn người trực. Trace có score `field_accuracy = 0.67`. Ảnh: [cp2-trace-T044.png](../../submission/evidence/cp2-trace-T044.png).
    2. `5413bfcdfdbba0580f80df1dccc683e0`, ticket **T019**: "màn hình 27 inch… bị ướt và hỏng mạch, trị giá **11.500.000 đồng**, cần xử lý gấp". Gold `P1 / escalate=true`. Output `{"priority": "P2", "escalate": false}`. Bỏ sót ca nghiêm trọng, đúng loại lỗi đắt nhất. Trace có score `field_accuracy = 0.33`. Ảnh: [cp2-trace-T019.png](../../submission/evidence/cp2-trace-T019.png).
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

- **Bạn sửa gì trong `v2.yaml`, nhắm vào điểm yếu nào ở CP2:**
  - `v2.yaml` (digest `sha256:36b8e3248426d004`) giữ nguyên model `logix-mini`, temperature 0.2, max_tokens 256 và tool schema. Tôi chỉ sửa prompt, nhắm vào đúng 2 field yếu ở CP2.
  - **Luật escalate:** "escalate = true khi và chỉ khi priority là P1; … Hạng VIP một mình không đủ để escalate". Luật này nhắm vào `escalate` 60%. Tôi rút luật từ dữ liệu: trong 60 ticket, 18/18 ticket P1 đều escalate và không ticket nào khác escalate. Các lỗi ở CP2 (T044 trễ 1 ngày + VIP bị escalate, T019 hàng hỏng 11,5 triệu không escalate) đúng là chỗ thiếu luật này.
  - **Luật P1/P2/P3:** P1 khi giao trễ ≥ 6 ngày, trễ 5 ngày với khách VIP, hàng hỏng ≥ 5.000.000đ hoặc của khách VIP, hoặc khách dọa báo chí/luật sư. P3 khi trễ 1 ngày hoặc câu hỏi chung. Còn lại P2. Luật này nhắm vào `priority` 70%; escalate lại phụ thuộc P1 nên cần cả hai.
  - **Một ví dụ có nhãn** cho ca P1.
  - `commit_message` ghi rõ sửa gì và vì sao.
  - **Tách tác động bằng ablation** `scratch/v2-escalate-only.yaml` (chỉ thêm luật escalate, report `eval-v2-escalate-only-5e02407a.json`, log [cp4-ablation-escalate-only.txt](../../submission/evidence/cp4-ablation-escalate-only.txt)): escalate 60 → **90%**, priority giữ nguyên 70%, score 85.0%. Như vậy luật escalate sửa được escalate; phần priority 70 → 95% đến từ luật P1/P2/P3 cộng ví dụ.
- **Metric v1 → v2** (release `rel-4c20d879da`, cùng 20 ticket `ds-afb371d29d`):

| Metric | v1 | v2 | Ghi chú |
|---|---|---|---|
| score | 75.0% | **93.3%** | score_drop = −0.1833 |
| category / priority / escalate | 95 / 70 / 60% | 95 / **95** / **90%** | |
| json_valid / tool_error | 100% / 0% | 100% / 0% | |
| p95 latency | 1 073.6 ms | 1 146.4 ms | ×1.0678 (giới hạn ×1.3) |
| cost / item | $0.000064 | $0.000091 | ×1.4219 (giới hạn ×2.0) |

- **Đánh đổi cost/latency so với giới hạn trong policy:**
  - Prompt dài hơn làm input token tăng. Trên cùng ticket T044, trace v1 dùng 260 token ($0.000066), trace v2 dùng 442 token ($0.000094).
  - Cost tăng **42%**, tức dùng khoảng 42% biên cho phép (giới hạn 100%). p95 tăng **6.8%** (giới hạn 30%).
  - Đổi lại score tăng 18.3 điểm và escalate sai giảm từ 8 xuống 2 ticket. Lỗi escalate tốn kém (báo động giả làm phiền người trực, bỏ sót P1 thì mất khách), nên tôi chấp nhận đánh đổi.
  - Không đổi sang `logix-pro`. Model đó có giá input/output gấp khoảng 17 lần, sẽ vượt `cost_ratio_max = 2.0`.
- **Release `paused` (judge-timeout) và `promoted`** (`release/audit_log.jsonl`):
  - `rel-ab693965b1`, `--judge-timeout 0.3`: judge chỉ chấm 14/20 ticket (coverage 70% < 90%) ở cả hai phía. Gate ra **INCONCLUSIVE**, action **`paused`**, production giữ v1. Evidence: `submission/reports/rel-ab693965b1-{baseline,candidate,gate}.json`. Đáng chú ý: trên 14 ticket được chấm, v2 trông còn đẹp hơn (priority 100%), nhưng gate vẫn không cho qua vì thiếu bằng chứng.
  - `rel-4c20d879da`, không timeout: gate **PASS** cả 5 check, action **`promoted`**, production chuyển v1 → v2 (`registry.json`: `label_history` ghi reason `rel-4c20d879da: gate PASS`; v2 được mirror sang Langfuse prompt version 3). Evidence: `submission/reports/rel-4c20d879da-{baseline,candidate,gate}.json`.
- **Link PR có check `eval-gate` xanh:**
  - **PR #2:** https://github.com/phungtr/K5-Track2-DAY26-PhungQuangTra-2A202604094-LLMOps-AgentOps-Release-Observability/pull/2
  - Run `48958465243`: job `gate` success. Log: 40 test pass, `gate release/bundles/v2.yaml` cho `GATE (gate-v1): PASS`, số liệu trùng lần chạy local.
  - Ảnh: [cp4-pr-green.png](../../submission/evidence/cp4-pr-green.png), [cp4-actions-run-summary.png](../../submission/evidence/cp4-actions-run-summary.png), [cp4-pr2-merged-1-check-passed.png](../../submission/evidence/cp4-pr2-merged-1-check-passed.png).
  - PR #1 bị merge khi GitHub Actions chưa bật trên fork nên **không có check nào** ([cp4-pr1-merged-without-checks.png](../../submission/evidence/cp4-pr1-merged-without-checks.png)). Xem mục 8.
- **So sánh trace v1 và v2 trên cùng một ticket** (T044, "chờ đơn… quá hạn 1 ngày… khách VIP", gold `P3 / escalate=false`, cùng release `rel-4c20d879da`):
  - v1 `97f1332f246e5ab07738f57416b3deed` (tag `baseline`, version `v1-417e8368`): output `P3, escalate: true`, field_accuracy 0.67.
  - v2 `7d2033dc70891b38573b9b3f545d2756` (tag `candidate`, version `cand-36b8e324`): output `P3, escalate: false`, field_accuracy 1.00.
  - Ảnh: [cp4-trace-v1-T044.png](../../submission/evidence/cp4-trace-v1-T044.png), [cp4-trace-v2-T044.png](../../submission/evidence/cp4-trace-v2-T044.png).

## 6. CP5 — Báo cáo sự cố hotfix

### Báo cáo sự cố INC-2604 — hotfix `v3-hotfix` làm hỏng 100% output JSON

**Tóm tắt:**
- Hotfix của đồng nghiệp ("Giảm chi phí output token theo yêu cầu tài chính") hạ `max_tokens` 256 → 40.
- Gate chặn ở CI (PR #3 đỏ). Sau đó hotfix bị override lên production theo yêu cầu Sales, và production trả JSON hỏng cho **20/20** ticket.
- Phát hiện sau 8 giây bằng eval production. Rollback về v2 mất **3,17 giây**. Production đứng ở v3 tổng cộng **66 giây**.
- Production cuối cùng: **v2** `sha256:36b8e3248426d004`.

- **Timeline** (2026-12-12, UTC; giờ VN = UTC+7):

| Giờ (UTC) | Sự kiện | Mã |
|---|---|---|
| 09:50:41 | `make-fault` sinh `release/bundles/v3-hotfix.yaml` từ production v2 (digest `sha256:e6e6a771054d6711`), commit trên branch `cp5-hotfix` | commit `1c104d1` |
| 09:51:16–09:51:35 | Mở PR #3. Workflow `eval-gate` **FAIL** (json_valid 0.0000, score_drop 0.9333), PR bị chặn, **không merge** | run `48959939583` |
| 09:55:53 | Sales ép lên trong tối: `release … --override emergency-promotion-v1 --reason "Sales yeu cau phat hanh ngay toi nay du gate FAIL" --ticket INC-2604`. Gate vẫn tính **FAIL**, action **`override-promoted`**, production v2 → v3 | `rel-87c0c7f8e8` |
| 09:56:01 | Quan sát production (`eval --label production`): score 0.0%, json_valid 0.0%, 20/20 `finish_reason=length` | run `eval-main-81c3692d`, report `eval-v3-hotfix-e6e6a771.json` |
| 09:56:59 | `rollback --to-version 2 --reason "Regression: JSON hong 100% sau override hotfix (max_tokens 40)" --ticket INC-2604`, production v3 → v2 | `rel-c3761721c2` |
| 09:57:10 | `release --candidate v3-hotfix.yaml` (không override): **FAIL**, action **`blocked`**, production giữ v2 | `rel-16c0b4efeb` |

  > **Sai lệch quy trình (tự ghi nhận):** theo CHECKPOINTS phải chạy `release` *không override* trước để có quyết định `blocked`, rồi mới override. Tôi đã đi thẳng vào lệnh override. Lúc đó production đã là v3 nên không chạy lại release thường được (CLI báo candidate trùng production). Vì vậy tôi rollback trước, rồi chạy release thường để gate ghi `blocked` chính thức (`rel-16c0b4efeb`). Trước khi override, gate **đã** chặn ở CI (PR #3 đỏ lúc 09:51), và bản ghi override cũng lưu `decision: FAIL`. Bài học: lệnh override không nên chạy được nếu chưa có một bản ghi `blocked` cho cùng digest (xem Phòng ngừa).

- **Thay đổi trong hotfix** (log [cp5-diff.txt](../../submission/evidence/cp5-diff.txt)):
  - `python src/run.py diff --a release/bundles/v2.yaml --b release/bundles/v3-hotfix.yaml` cho "Trường pinned khác nhau: ['params']" với `max_tokens 256 → 40`. Temperature 0.2 giữ nguyên; prompt, tools và model **giống hệt** (tôi đã kiểm bằng so sánh nội dung đã parse).
  - Diff văn bản của file thì rất nhiễu, vì `make-fault` ghi lại YAML theo kiểu khác (prompt thành chuỗi trích dẫn, thụt lề tools khác). Review bằng mắt rất dễ bỏ sót đúng một dòng `max_tokens`. Diff theo trường pinned chỉ ra ngay.
- **Nguyên nhân gốc và chuỗi bằng chứng:**
  1. **Trường bị đổi:** `params.max_tokens` 256 → 40. Câu trả lời JSON của bundle này cần **54–63 output token** (trung vị 61, tính trên 20 ticket của tôi), nên trần 40 thấp hơn cả câu trả lời ngắn nhất.
  2. **Biểu hiện trong trace** (lọc Version `cand-e6e6a771` / `v3-e6e6a771` trên Langfuse; chi tiết [cp5-traces-hotfix.txt](../../submission/evidence/cp5-traces-hotfix.txt)):
     - `0635379a770b4a5f8fe0bb97c2147c83` (T004, release `rel-87c0c7f8e8`): generation **level WARNING** "JSON không hợp lệ (finish_reason=length)", `max_tokens: 40`, **usage output = 40** (chạm trần). Output bị cắt giữa chừng: `{"category": "hang_hong", "priority": "P2", "escalate": false, "summary": "[hang_hong/P2] Đơn LX473960: máy lọc không kh`. Score `json_valid = 0`, `field_accuracy = 0`. Ảnh: [cp5-trace-T004.png](../../submission/evidence/cp5-trace-T004.png).
     - `072c803d29928ff4a1c02af8b25a7571` (T005): cùng biểu hiện, output dừng ở `…(tủ lạnh mi`. Ảnh: [cp5-trace-T005.png](../../submission/evidence/cp5-trace-T005.png).
     - `5063c5cdf585553b6c7dc1ec0afbd19b` (T004, trong lúc v3 **đang là production**): cùng biểu hiện.
     - Đối chứng: T004 trên v2 (`ac2268761d47abc208d9791435d39383`) có `finish_reason=stop`, JSON hợp lệ.
     - Điểm đáng chú ý: phần phân loại trong output bị cắt **vẫn đúng** (T004 gold là `hang_hong / P2 / false`). Mô hình "biết" đáp án, nhưng JSON thiếu dấu đóng nên hệ thống phía sau không parse được, và **mọi** ticket trở thành vô dụng.
  3. **Check gate hỏng** (report `rel-87c0c7f8e8-gate.json`, `rel-16c0b4efeb-gate.json`, CI run `48959939583`):
     - `json_valid_rate = 0.0000` < 0.95 ❌.
     - `score_drop = 0.9333` > 0.02 ❌ (93.3% → 0.0%).
     - Ba check còn lại **đạt và còn đẹp hơn**: `cost_ratio = 0.8681`, `p95_latency_ratio = 0.8901`, `tool_error_rate = 0`. Hotfix đúng là giảm cost 13% và latency 11%, bằng cách làm hỏng mọi câu trả lời. Commit message đúng sự thật một nửa nên rất thuyết phục.
- **Nếu policy chỉ có ngưỡng tuyệt đối:**
  - **Vẫn bắt được**, vì `json_valid_rate` 0.0000 < `json_valid_rate_min` 0.95. Đây là lỗi thảm họa, không cần baseline.
  - Tôi thử thêm các biến thể `max_tokens` 40–56 trên bundle v2 (offline). Mọi mức làm hỏng JSON đều hỏng nặng: ở 54, json_valid đã chỉ còn 0.80. Vì vậy với *loại* lỗi này, ngưỡng tuyệt đối đủ.
  - Nhưng ngưỡng tuyệt đối sẽ **bỏ lọt** loại lỗi "tụt vài điểm" như bundle CP3 `scratch/v1-temp.yaml`: JSON 100%, tool error 0%, mà score vẫn tụt 3.3 điểm. Chỉ check `score_drop` so với baseline bắt được. Hơn nữa, nếu chỉ có ngưỡng tuyệt đối thì hai check cost/latency tương đối (đang *đạt* với hotfix) cũng mất, và không ai nhìn thấy rằng hotfix "tốt hơn" theo đúng các trục mà commit message nhắm tới.
- **Override:**
  - Bản ghi audit `rel-87c0c7f8e8` có `override = {name: "emergency-promotion-v1", reason: "Sales yeu cau phat hanh ngay toi nay du gate FAIL", ticket: "INC-2604"}`, `decision: FAIL`, actor `student-2A202604094`.
  - Code `decide_and_record` từ chối override không có trong `allowed_overrides` hoặc thiếu reason/ticket (raise `ValueError`, không promote, không ghi audit; có test riêng).
  - **Override nên được kiểm soát thế nào:**
    1. Hai người: người yêu cầu (Sales) khác người duyệt (on-call lead/eng manager), và ticket phải ở trạng thái đã duyệt.
    2. **Không cho override khi check an toàn hỏng** (`json_valid_rate`, `tool_error_rate`). Override chỉ dành cho check "mềm" (latency/cost) có lý do kinh doanh. Với sự cố này, override đáng lẽ bị từ chối ngay.
    3. Override phải đi kèm **canary nhỏ + tự động rollback** (ví dụ 5% session theo B1, abort nếu json_valid < 0.95 trong N phút) thay vì 100% production.
    4. Override có hạn: tự hết hiệu lực sau 24h nếu không có bản fix qua gate.
    5. Phải có bản ghi `blocked` cho cùng digest trước khi override. Số lần override được báo cáo hằng tuần.
- **Rollback:**
  - Lệnh: `python src/run.py rollback --to-version 2 --reason "Regression: JSON hong 100% sau override hotfix (max_tokens 40)" --ticket INC-2604` (log [cp5-rollback.txt](../../submission/evidence/cp5-rollback.txt)).
  - Thời gian **3,17 giây** wall-clock, gồm khởi động Python và dời nhãn trên Langfuse. Từ lúc override tới lúc về v2 là 66 giây.
  - Cần: version đích đã đăng ký và bất biến (v2, digest khớp), quyền dời nhãn, reason và ticket.
  - Nhanh hơn rollback code vì **không build, không deploy, không chạy lại eval**. Rollback chỉ là dời con trỏ `production` từ v3 về v2 trong registry (và trên Langfuse Prompt Management). Bundle v2 vẫn còn nguyên với đúng digest đã qua gate, nên khôi phục đúng thứ đã chạy trước đó. Rollback code phải revert commit, chạy CI, build và deploy lại, tốn hàng chục phút. Audit ghi `rolled-back`, `production_version_after: 2`.
- **Phòng ngừa:**
  1. **Branch protection** cho `main`: bắt buộc status check `gate` và 1 reviewer (CODEOWNERS) cho `release/bundles/**`. Ở lab này PR #1 đã merge được khi gate chưa từng chạy, và PR #3 đỏ vẫn hiện nút Merge.
  2. **Thêm check vào policy** (tăng `policy_version` → `gate-v2`):
     - `finish_reason_length_rate ≤ 1%` (bắt sớm việc chạm trần token, kể cả khi JSON chưa hỏng).
     - Lint tĩnh: `max_tokens ≥ 1.3 × p99 output token của baseline` (ở đây ≥ 82).
  3. **Mô tả PR tự đính kèm `run.py diff`** (diff theo trường pinned), vì diff văn bản che mất thay đổi.
  4. **Override có kiểm soát** như trên, và release theo **canary sticky** (B1) thay vì 100% ngay.
  5. **Cảnh báo production** theo `json_valid` / `finish_reason=length` trên trace, để phát hiện trong vài phút ngay cả khi gate bị bỏ qua.
- **Link PR có check `eval-gate` đỏ:**
  - **PR #3** (mở, không merge): https://github.com/phungtr/K5-Track2-DAY26-PhungQuangTra-2A202604094-LLMOps-AgentOps-Release-Observability/pull/3
  - Run `48959939583`.
  - Ảnh: [cp5-pr-red.png](../../submission/evidence/cp5-pr-red.png), [cp5-ci-gate-fail-log.png](../../submission/evidence/cp5-ci-gate-fail-log.png).
  - Log override và quan sát: [cp5-override-observe.txt](../../submission/evidence/cp5-override-observe.txt). Log blocked: [cp5-release-blocked.txt](../../submission/evidence/cp5-release-blocked.txt).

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
- **Không có `gh` CLI:** push branch bằng git và mở Pull Request trên giao diện web GitHub. Vì repo là **fork** của `VinUni-AI20k/...`, tôi mở PR bằng link `compare/main...<branch>` để base là `main` của repo tôi, không gửi nhầm vào repo gốc của lớp.
- **GitHub Actions bị tắt trên fork → PR #1 merge mà không qua gate.**
  - PR #1 (`cp4-v2-candidate`, thêm `v2.yaml`) có tab Checks = 0 và đã bị merge (09:22 UTC) trước khi tôi nhận ra workflow chưa từng chạy: API `actions/runs` trả `total_count: 0`, vì fork mặc định không chạy workflow.
  - Cách xử lý: bật Actions (Settings → Actions → Allow all actions; tab Actions → enable workflows), rồi mở PR #2 (`cp4-v2-gate`) chỉ sửa dòng `description` của `v2.yaml` (không đổi digest) để gate chạy lại trên đúng v2. Sau khi close/reopen PR, run `48958465243` **success**.
  - Đây chính là kịch bản slide §1 cảnh báo: gate tồn tại nhưng không được *bắt buộc*. Vì vậy tôi đề xuất branch protection ở mục Phòng ngừa.
- **Thứ tự CP4 lệch checklist:**
  - PR #2 được merge ngay sau khi check xanh, trước khi chạy `release` PAUSED/PROMOTED. Release chính thức chạy trên `main` sau đó: `rel-ab693965b1` paused, `rel-4c20d879da` promoted.
  - Trước đó, lúc 09:26 UTC, tôi đã chạy thử release trên branch `cp4-v2-candidate` (`rel-e623c1ea10` paused, `rel-b9f4bd4a16` promoted, commit `788ecda`). Commit này **không được merge vào `main`**, nên không thuộc audit chính thức. Nó cũng là lý do v2 có `langfuse_version: 3` (prompt trên Langfuse được tạo 2 lần cho cùng digest từ hai registry khác nhau).
- **Dán khối lệnh PowerShell bị chạy 2 lần:** lần chạy thứ hai của `release` bị CLI tự chặn ("Candidate giống hệt production (cùng digest)") trước khi ghi gì, nên audit không có dòng thừa. Từ đó tôi chạy từng lệnh một.
- **CP5 bỏ sót bước release không override:** xem ghi chú "Sai lệch quy trình" ở mục 6. Đã khắc phục bằng rollback rồi release thường (`rel-16c0b4efeb` blocked).
- **Cảnh báo "Node.js 20 is deprecated"** trên GitHub Actions (checkout@v4, setup-python@v5): không ảnh hưởng kết quả. File workflow thuộc danh sách không được sửa nên tôi giữ nguyên.
- **Public key Langfuse** mới không có tiền tố `pk-lf-` như `.env.example`, nhưng `auth_check()` vẫn trả `True`.

## 9. Tự đánh giá

- **Điểm tự chấm theo `RUBRIC.md`:**

| Tiêu chí | Tự chấm | Lý do |
|---|---:|---|
| C1 — Trace ADK | 10/10 | 4 trace đúng yêu cầu (trace id + ảnh), giải thích `run_async` có thí nghiệm `run()` trên chính phiên bản ADK 2.16.1 |
| C2 — Release unit + baseline | 15/15 | 3 test digest công khai + 6 test digest tự viết pass (`pytest -q`: 40 passed, cả trên CI); report v1 có trace version `v1-417e8368`; field yếu nhất `escalate` với 2 trace; thử sửa v1 sau khi đăng ký |
| C3 — Eval gate | 25/25 | 3 test gate công khai + 12 test biên tự viết pass; có INCONCLUSIVE (n = 10) và FAIL chỉ ở `score_drop` (temperature 0.5) |
| C4 — Candidate + phát hành | 18/20 | 3 test release công khai + 7 test tự viết pass; v2 PASS, nhắm đúng escalate/priority, có ablation và số trước/sau, nêu đánh đổi; audit paused → promoted; PR #2 xanh. Trừ cho việc PR #1 merge khi chưa có gate và merge PR #2 trước khi chạy release |
| C5 — Sự cố hotfix | 18/20 | PR #3 đỏ, audit đủ `blocked`, `override-promoted` (reason + ticket), `rolled-back`, production cuối là v2; nguyên nhân gốc có diff + check + 3 trace; trả lời câu ngưỡng tuyệt đối bằng số. Trừ vì override chạy trước khi có bản ghi `blocked` |
| C6 — Báo cáo + nộp | 9/10 | Đúng tên repo/file, đủ file JSON; tôi chạy lại cả 20 report bằng `--no-trace` và ra đúng số liệu đã nộp. Có ảnh trace CP1 (4 ảnh), CP2 (lọc version + 2 trace lỗi), CP4 (so v1/v2), CP5 (2 trace hotfix bị cắt JSON) |
| **Tổng** | **95/100** | |
| B1 — Canary | 5/5 | `assign`/`abort` đúng; 4 test tự viết fail khi `assign` bốc thăm lại (đã thử) |
| B2 — Drift | 5/5 | PSI 0.4234, metric production trên peak, đề xuất cảnh báo theo cửa sổ + cỡ mẫu + kết hợp metric chất lượng |

- **Điều tôi học được nhiều nhất:**
  1. **Gate chỉ mạnh bằng cách nó được bắt buộc.** Gate của tôi đúng trên lý thuyết và qua test, nhưng PR #1 vẫn merge được khi workflow chưa từng chạy, còn PR #3 đỏ vẫn hiện nút Merge. Thiếu branch protection thì "eval-gated CI" chỉ là gợi ý.
  2. **Bản hotfix nguy hiểm nhất là bản cải thiện đúng chỉ số mà người viết nhắm tới.** `v3-hotfix` giảm cost 13% và latency 11% thật, và commit message không sai, nhưng 100% câu trả lời vô dụng. Gate phải đo chất lượng *so với baseline*, không chỉ đo thứ người đổi muốn tối ưu.
  3. **Trace giúp tìm nguyên nhân trong vài phút.** Từ `finish_reason=length`, `usage.output = 40` và output bị cắt giữa chuỗi, tôi lần ra ngay trường `max_tokens`, nhanh hơn nhiều so với đọc diff YAML (diff văn bản lại rất nhiễu).
  4. **Version bất biến + nhãn di động** làm rollback chỉ còn 3 giây, và audit kể lại được toàn bộ câu chuyện: ai, khi nào, vì sao, với bằng chứng nào.

## 10. Tài liệu tham khảo

- Tài liệu đã dùng:
  - Bài giảng Day26 — LLMOps & AgentOps (AI Thực Chiến, VinUni, cohort 5): <https://aithucchien.vinuni.edu.vn/path-player?courseid=ai20k-cohort-5-l34-t2&unit=6b08159a44588ef02e05f1d0>
  - Langfuse Cookbook "Observability for Google ADK" (link trong `src/part1_adk_tracing.py`).
  - Langfuse docs — Deprecated API migration (traces → `/api/public/v2/observations`): <https://langfuse.com/faq/all/deprecated-api-migration#traces>
  - Mã nguồn google-adk 2.16.1 (`google/adk/runners.py`, `google/adk/workflow/_graph.py`) để xác định cú pháp `Workflow(edges=...)` và hành vi `Runner.run()`.
- Công cụ AI đã dùng, dùng cho phần nào: Claude Code (Claude Opus) — đọc đề, gợi ý cài đặt các TODO (`compute_digest`, `decide`, `decide_and_record`, CP1, bonus), viết test biên, phân tích dữ liệu ticket để thiết kế luật trong `v2.yaml`, soạn nháp báo cáo. Tôi tự chạy lại mọi lệnh, đối chiếu số liệu với report/trace của mình và chịu trách nhiệm với nội dung nộp.
