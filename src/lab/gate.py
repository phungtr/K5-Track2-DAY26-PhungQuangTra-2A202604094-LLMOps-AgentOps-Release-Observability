"""Eval gate: so candidate với baseline theo policy có version (slide §3).

Gate không trả lời "candidate có tốt không" mà trả lời "có đủ bằng chứng để cho candidate đi tiếp không".
Ba kết quả:
- PASS: đủ bằng chứng và mọi check đạt.
- FAIL: đủ bằng chứng nhưng ít nhất một check không đạt.
- INCONCLUSIVE: chưa đủ bằng chứng -> KHÔNG được coi là pass.
"""

DECISIONS = ("PASS", "FAIL", "INCONCLUSIVE")
REQUIRED_METRICS = ("n", "judge_coverage", "json_valid_rate", "score", "tool_error_rate",
                    "p95_latency_ms", "cost_per_item_usd")
QUALITY_CHECKS = ("json_valid_rate", "tool_error_rate", "score_drop", "p95_latency_ratio", "cost_ratio")
EPS = 1e-9


def check(name: str, value, op: str, threshold) -> dict:
    """Tiện ích có sẵn: so `value` với `threshold`. `op` là "<=" hoặc ">="; bằng ngưỡng được tính là đạt."""
    if op == "<=":
        ok = value <= threshold + EPS
    elif op == ">=":
        ok = value >= threshold - EPS
    else:
        raise ValueError(op)
    return {"name": name, "value": value, "op": op, "threshold": threshold, "ok": ok}


def decide(baseline: dict, candidate: dict, policy: dict) -> dict:
    """Quyết định PASS / FAIL / INCONCLUSIVE.

    Tham số:
        baseline, candidate: dict metric (phần `metrics` trong report của `evaluate`).
        policy: nội dung `release/policy.yaml`.

    Trả về dict:
        {
          "decision": "PASS" | "FAIL" | "INCONCLUSIVE",
          "policy_version": policy["policy_version"],
          "checks": [ <dict do check() tạo ra>, ... ],
          "reasons": [ <chuỗi giải thích cho từng vấn đề>, ... ],
        }

    Luật (test công khai và test ẩn kiểm tra đúng các luật này):
    1. Bằng chứng — kiểm cho CẢ baseline và candidate:
       - mọi key trong REQUIRED_METRICS phải có mặt và khác None;
       - n >= policy["min_samples"];
       - judge_coverage >= policy["min_judge_coverage"];
       - baseline p95_latency_ms > 0 và baseline cost_per_item_usd > 0 (để tính được tỉ lệ).
       Thiếu bất kỳ điều nào -> "INCONCLUSIVE" (ưu tiên hơn FAIL), `reasons` nêu rõ thiếu gì.
    2. Nếu đủ bằng chứng, tạo đúng 5 check theo tên trong QUALITY_CHECKS:
       - "json_valid_rate":   candidate.json_valid_rate  >= absolute.json_valid_rate_min
       - "tool_error_rate":   candidate.tool_error_rate  <= absolute.tool_error_rate_max
       - "score_drop":        baseline.score - candidate.score <= relative.score_drop_max
       - "p95_latency_ratio": candidate.p95 / baseline.p95 <= relative.p95_latency_ratio_max
       - "cost_ratio":        candidate.cost / baseline.cost <= relative.cost_ratio_max
       Phải tính ĐỦ cả 5 check (không dừng ở check hỏng đầu tiên).
    3. Có check không đạt -> "FAIL", mỗi check hỏng có một dòng trong `reasons`. Ngược lại -> "PASS".

    Lưu ý: "score_drop" so với baseline chứ không so với một ngưỡng tuyệt đối, để bắt được trường hợp
    "tụt vài điểm nhưng vẫn trên ngưỡng" (slide §3, eval gate trong thực tế).
    """
    result = {"decision": None, "policy_version": policy["policy_version"], "checks": [], "reasons": []}

    # 1. Bằng chứng: kiểm cho cả hai phía. Thiếu bất kỳ điều gì -> INCONCLUSIVE (ưu tiên hơn FAIL).
    missing = _evidence_problems("baseline", baseline, policy) + _evidence_problems("candidate", candidate, policy)
    if missing:
        result["decision"] = "INCONCLUSIVE"
        result["reasons"] = missing
        return result

    # 2. Đủ bằng chứng: tính ĐỦ 5 check, không dừng ở check hỏng đầu tiên.
    absolute, relative = policy["absolute"], policy["relative"]
    checks = [
        check("json_valid_rate", candidate["json_valid_rate"], ">=", absolute["json_valid_rate_min"]),
        check("tool_error_rate", candidate["tool_error_rate"], "<=", absolute["tool_error_rate_max"]),
        check("score_drop", baseline["score"] - candidate["score"], "<=", relative["score_drop_max"]),
        check("p95_latency_ratio", candidate["p95_latency_ms"] / baseline["p95_latency_ms"], "<=",
              relative["p95_latency_ratio_max"]),
        check("cost_ratio", candidate["cost_per_item_usd"] / baseline["cost_per_item_usd"], "<=",
              relative["cost_ratio_max"]),
    ]
    result["checks"] = checks

    # 3. Có check hỏng -> FAIL, mỗi check hỏng một dòng lý do.
    failed = [c for c in checks if not c["ok"]]
    result["reasons"] = [f"{c['name']} = {_fmt(c['value'])} không đạt {c['op']} {c['threshold']}" for c in failed]
    result["decision"] = "FAIL" if failed else "PASS"
    return result


def _is_missing(value) -> bool:
    """None, không phải số, hoặc NaN đều coi là thiếu bằng chứng."""
    if value is None or isinstance(value, bool) or not isinstance(value, (int, float)):
        return True
    return value != value  # NaN


def _evidence_problems(side: str, m: dict, policy: dict) -> list[str]:
    if not isinstance(m, dict):
        return [f"{side}: không có metric"]
    problems = [f"{side}: thiếu metric '{k}'" for k in REQUIRED_METRICS if _is_missing(m.get(k))]
    if not _is_missing(m.get("n")) and m["n"] < policy["min_samples"]:
        problems.append(f"{side}: n = {m['n']} < min_samples {policy['min_samples']}")
    cov = m.get("judge_coverage")
    if not _is_missing(cov) and cov < policy["min_judge_coverage"] - EPS:
        problems.append(f"{side}: judge_coverage = {_fmt(cov)} < min_judge_coverage {policy['min_judge_coverage']}")
    if side == "baseline":
        for k in ("p95_latency_ms", "cost_per_item_usd"):
            if not _is_missing(m.get(k)) and m[k] <= 0:
                problems.append(f"baseline: {k} = {m[k]} phải > 0 để tính tỉ lệ")
    return problems


def _fmt(v) -> str:
    return f"{v:.4f}" if isinstance(v, float) else str(v)
