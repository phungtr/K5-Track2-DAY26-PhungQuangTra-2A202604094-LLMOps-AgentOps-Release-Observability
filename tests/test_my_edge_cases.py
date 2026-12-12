"""Test tự viết cho các trường hợp biên của digest, gate, release và drift (bổ sung cho test_public.py)."""

import json
import math

import pytest

from lab.bundle import compute_digest
from lab.drift import psi
from lab.gate import QUALITY_CHECKS, decide

BUNDLE = {"name": "x", "model": "logix-mini", "params": {"temperature": 0.2, "max_tokens": 256},
          "prompt": "Trả về JSON", "tools": [{"name": "lookup_order", "parameters": {"order_id": "string"}}]}


# ---------- digest ----------
def test_digest_ignores_key_order_including_nested():
    reordered = {"tools": BUNDLE["tools"], "prompt": BUNDLE["prompt"],
                 "params": {"max_tokens": 256, "temperature": 0.2}, "model": "logix-mini"}
    assert compute_digest(reordered) == compute_digest(BUNDLE)


@pytest.mark.parametrize("field,value", [
    ("model", "logix-pro"), ("prompt", "Trả về JSON."),
    ("tools", [{"name": "lookup_order", "parameters": {"orderId": "string"}}]),
    ("params", {"temperature": 0.2, "max_tokens": 40}),
])
def test_digest_changes_on_every_pinned_field(field, value):
    assert compute_digest({**BUNDLE, field: value}) != compute_digest(BUNDLE)


def test_digest_ignores_all_descriptive_fields():
    noisy = {**BUNDLE, "name": "khác", "commit_message": "abc", "owner": "ai đó"}
    assert compute_digest(noisy) == compute_digest(BUNDLE)


# ---------- gate ----------
def test_small_drop_above_absolute_floor_still_fails(policy, metrics):
    """Tụt 3 điểm, mọi ngưỡng tuyệt đối vẫn đạt -> vẫn FAIL vì so với baseline."""
    g = decide(metrics(score=0.75), metrics(score=0.72), policy)
    assert g["decision"] == "FAIL"
    assert [c["name"] for c in g["checks"] if not c["ok"]] == ["score_drop"]


def test_drop_exactly_at_threshold_passes(policy, metrics):
    g = decide(metrics(score=0.80), metrics(score=0.78), policy)
    assert g["decision"] == "PASS"


def test_all_five_checks_computed_even_when_several_fail(policy, metrics):
    g = decide(metrics(), metrics(json_valid_rate=0.5, tool_error_rate=0.5, score=0.1,
                                  p95_latency_ms=5000.0, cost_per_item_usd=0.001), policy)
    assert g["decision"] == "FAIL"
    assert [c["name"] for c in g["checks"]] == list(QUALITY_CHECKS)
    assert not any(c["ok"] for c in g["checks"])
    assert len(g["reasons"]) == 5


@pytest.mark.parametrize("side,kw", [
    ("candidate", {"score": None}),
    ("candidate", {"judge_coverage": 0.7}),
    ("baseline", {"n": 3}),
    ("baseline", {"p95_latency_ms": 0.0}),
    ("baseline", {"cost_per_item_usd": 0.0}),
    ("candidate", {"cost_per_item_usd": float("nan")}),
])
def test_missing_evidence_is_inconclusive(policy, metrics, side, kw):
    base, cand = (metrics(**kw), metrics()) if side == "baseline" else (metrics(), metrics(**kw))
    g = decide(base, cand, policy)
    assert g["decision"] == "INCONCLUSIVE" and g["reasons"]


def test_missing_key_is_inconclusive(policy, metrics):
    cand = metrics()
    del cand["tool_error_rate"]
    assert decide(metrics(), cand, policy)["decision"] == "INCONCLUSIVE"


def test_inconclusive_takes_priority_over_fail(policy, metrics):
    g = decide(metrics(), metrics(n=5, json_valid_rate=0.0, score=0.0), policy)
    assert g["decision"] == "INCONCLUSIVE"


def test_gate_result_carries_policy_version(policy, metrics):
    assert decide(metrics(), metrics(), policy)["policy_version"] == policy["policy_version"]


# ---------- release ----------
class FakeRegistry:
    def __init__(self):
        self.labels = {"production": 1}
        self.versions = {1: {"version": 1, "digest": "sha256:aaaa"}}

    def register(self, bundle):
        for e in self.versions.values():
            if e["digest"] == bundle.digest:
                return e
        v = max(self.versions) + 1
        self.versions[v] = {"version": v, "digest": bundle.digest}
        return self.versions[v]

    def set_label(self, version, label="production", reason=""):
        self.labels[label] = version
        return self.versions[version]

    def by_label(self, label="production"):
        return self.versions[self.labels[label]]


class FakeBundle:
    digest = "sha256:bbbb"
    data = {}
    path = None


def _run(tmp_path, policy, decision, override=None, reg=None):
    from lab.release import decide_and_record

    reg = reg or FakeRegistry()
    rec = decide_and_record(release_id="rel-x", gate_result={"decision": decision}, candidate=FakeBundle(),
                            baseline_entry=reg.by_label(), registry=reg, audit_path=tmp_path / "audit.jsonl",
                            policy=policy, dataset_version="ds-x", evidence={"gate": "g.json"}, actor="me",
                            override=override)
    return reg, rec


def test_inconclusive_pauses_without_touching_production(tmp_path, policy):
    reg, rec = _run(tmp_path, policy, "INCONCLUSIVE")
    assert rec["action"] == "paused" and reg.labels["production"] == 1
    assert rec["production_version_after"] == 1 and rec["candidate_version"] == 2


def test_valid_override_promotes_and_is_audited(tmp_path, policy):
    ov = {"name": "emergency-promotion-v1", "reason": "Sales ép", "ticket": "INC-1"}
    reg, rec = _run(tmp_path, policy, "FAIL", override=ov)
    assert rec["action"] == "override-promoted" and reg.labels["production"] == 2
    line = json.loads((tmp_path / "audit.jsonl").read_text(encoding="utf-8"))
    assert line["override"] == ov and line["production_version_after"] == 2 and line["release_id"] == "rel-x"


@pytest.mark.parametrize("ov", [
    {"name": "yolo", "reason": "gấp", "ticket": "INC-1"},
    {"name": "emergency-promotion-v1", "reason": "", "ticket": "INC-1"},
    {"name": "emergency-promotion-v1", "reason": "   ", "ticket": "INC-1"},
    {"name": "emergency-promotion-v1", "reason": "gấp"},
])
def test_invalid_override_raises_and_leaves_no_trace(tmp_path, policy, ov):
    reg = FakeRegistry()
    with pytest.raises(ValueError):
        _run(tmp_path, policy, "FAIL", override=ov, reg=reg)
    assert reg.labels["production"] == 1
    assert not (tmp_path / "audit.jsonl").exists()


def test_audit_record_has_all_fields(tmp_path, policy):
    from lab.release import AUDIT_FIELDS

    _, rec = _run(tmp_path, policy, "PASS")
    assert set(AUDIT_FIELDS) <= set(rec)
    assert rec["stage"] == "production" and rec["override"] is None
    assert rec["policy_version"] == policy["policy_version"] and rec["dataset_version"] == "ds-x"


# ---------- drift ----------
def test_psi_zero_for_identical_and_positive_otherwise():
    e = {"a": 0.5, "b": 0.5}
    assert psi(e, e) == 0
    assert psi(e, {"a": 0.9, "b": 0.1}) > 0


def test_psi_handles_missing_category_with_eps():
    v = psi({"a": 1.0}, {"a": 0.5, "b": 0.5})
    expected = (0.5 - 1.0) * math.log(0.5 / 1.0) + (0.5 - 1e-4) * math.log(0.5 / 1e-4)
    assert v == pytest.approx(expected)
