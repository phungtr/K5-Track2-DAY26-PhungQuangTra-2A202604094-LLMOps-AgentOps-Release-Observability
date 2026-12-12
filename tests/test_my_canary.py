"""B1 — test tự viết cho StickyRouter (canary giữ nguyên bundle theo session).

Các test này cố ý chọn session có bucket nằm giữa hai mức tỉ lệ canary, nên một `assign` "bốc thăm lại"
theo tỉ lệ hiện tại ở mỗi lượt sẽ đổi cohort giữa chừng và làm test fail.
"""

from lab.canary import StickyRouter


def _sessions_with_bucket(router, lo, hi, count):
    """Tìm `count` session_id có bucket trong [lo, hi)."""
    found, i = [], 0
    while len(found) < count:
        sid = f"ticket-{i}"
        if lo <= router.bucket(sid) < hi:
            found.append(sid)
        i += 1
    return found


def test_ramp_up_does_not_move_open_stable_sessions():
    """5% -> 25% -> 50%: ticket đang mở ở stable phải ở stable tới khi đóng."""
    r = StickyRouter()
    r.set_percent(5)
    sid = _sessions_with_bucket(r, 5, 25, 1)[0]     # 5 <= bucket < 25: stable ở 5%, "canary" nếu bốc lại ở 25%
    assert r.assign(sid) == "stable"
    for pct in (25, 50):
        r.set_percent(pct)
        assert r.assign(sid) == "stable", f"session đổi bundle giữa chừng khi tăng lên {pct}%"
    # Ticket đóng rồi mở lại (session mới cùng id) mới được áp tỉ lệ hiện tại.
    r.end_session(sid)
    assert r.assign(sid) == "canary"


def test_ramp_down_does_not_move_open_canary_sessions():
    """Giảm 50% -> 5% (không abort): session đã ở canary vẫn ở canary, không bị cắt ngang."""
    r = StickyRouter()
    r.set_percent(50)
    sid = _sessions_with_bucket(r, 5, 50, 1)[0]
    assert r.assign(sid) == "canary"
    r.set_percent(5)
    assert r.assign(sid) == "canary"


def test_abort_routes_new_sessions_to_stable_and_returns_canary_to_drain():
    r = StickyRouter()
    r.set_percent(25)
    canary = _sessions_with_bucket(r, 0, 25, 3)
    stable = _sessions_with_bucket(r, 25, 100, 2)
    for sid in canary + stable:
        r.assign(sid)

    drained = r.abort()

    assert drained == sorted(canary)                 # chỉ session canary, đã sắp xếp, để drain có kiểm soát
    assert r.canary_percent == 0 and r.aborted
    # Session canary đang mở giữ nguyên bundle tới khi được drain (không đổi giữa chừng).
    assert all(r.assign(sid) == "canary" for sid in canary)
    assert all(r.assign(sid) == "stable" for sid in stable)
    # Session mới, kể cả có bucket rất nhỏ, đều đi stable sau abort; set_percent cũng không mở lại canary.
    new_sid = _sessions_with_bucket(r, 0, 5, 4)[-1]
    r.set_percent(50)
    assert r.assign(new_sid) == "stable"


def test_assignment_is_stable_across_many_turns():
    """Một ticket nhiều lượt: mọi lượt cùng cohort dù tỉ lệ đổi liên tục."""
    r = StickyRouter()
    r.set_percent(10)
    sids = [f"s{i}" for i in range(200)]
    first = {sid: r.assign(sid) for sid in sids}
    for pct in (0, 100, 37, 5, 90):
        r.set_percent(pct)
        assert {sid: r.assign(sid) for sid in sids} == first
