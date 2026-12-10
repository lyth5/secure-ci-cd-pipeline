from datetime import datetime, timezone
from dora_exporter import compute, render

NOW = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)


def run(created, finished, conclusion, sha, commit=None):
    return {"conclusion": conclusion, "created_at": created, "updated_at": finished,
            "head_sha": sha, "commit_ts": commit or created}


def test_empty():
    m = compute([], {}, NOW)
    assert m["deployments_success"] == 0 and m["change_failure_rate"] is None
    assert m["lead_time_median_seconds"] is None and m["last_deployment_timestamp"] is None
    assert "dora_deployments" in render(m, 1.0, 0)


def test_basic_flow():
    runs = [
        run("2026-12-01T10:00:00Z", "2026-12-01T10:02:00Z", "success", "a"),
        run("2026-12-02T10:00:00Z", "2026-12-02T10:02:00Z", "failure", "b"),   # gate blocked a release
        run("2026-12-02T11:00:00Z", "2026-12-02T11:03:00Z", "success", "c"),   # fixed an hour later
        run("2026-12-03T10:00:00Z", "2026-12-03T10:02:00Z", "cancelled", "d"),  # ignored
        run("2026-12-04T10:00:00Z", "2026-12-04T10:02:00Z", "success", "e"),
    ]
    prs = {"a": "2026-12-01T09:50:00Z", "c": "2026-12-02T09:00:00Z"}
    m = compute(runs, prs, NOW)
    assert (m["deployments_success"], m["deployments_failed"]) == (3, 1)
    assert abs(m["change_failure_rate"] - 0.25) < 1e-9
    # lead times: a=12min=720s, c=2h03m=7380s, e=no PR -> 2min=120s ; median = 720
    assert m["lead_time_median_seconds"] == 720 and m["lead_time_last_seconds"] == 120
    # failure finished 10:02, next success finished 11:03 -> 3660 s
    assert m["mttr_median_seconds"] == 3660 and m["open_failures"] == 0
    assert abs(m["deployment_frequency_per_day"] - 0.1) < 1e-9
    text = render(m, 1.0, 2)
    assert 'dora_deployments{result="success"} 3' in text and "dora_exporter_errors_total 2" in text


def test_failure_streak_and_open():
    runs = [
        run("2026-12-05T10:00:00Z", "2026-12-05T10:02:00Z", "failure", "a"),
        run("2026-12-05T11:00:00Z", "2026-12-05T11:02:00Z", "failure", "b"),   # same streak
        run("2026-12-05T12:00:00Z", "2026-12-05T12:05:00Z", "success", "c"),
        run("2026-12-08T10:00:00Z", "2026-12-08T10:02:00Z", "failure", "d"),   # still open
    ]
    m = compute(runs, {}, NOW)
    # first failure finished 10:02, next success finished 12:05 -> 2h03m
    assert m["mttr_median_seconds"] == 2 * 3600 + 3 * 60 and m["open_failures"] == 1


def test_old_runs_outside_window():
    runs = [run("2026-10-01T10:00:00Z", "2026-10-01T10:02:00Z", "success", "x")]
    m = compute(runs, {}, NOW)
    assert m["deployments_success"] == 0 and m["last_deployment_timestamp"] is not None


if __name__ == "__main__":
    failed = 0
    for name in sorted(n for n in dir() if n.startswith("test_")):
        try:
            globals()[name]()
            print("PASS", name)
        except AssertionError:
            failed += 1
            print("FAIL", name)
    raise SystemExit(1 if failed else 0)
