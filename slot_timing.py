"""Read-only timing evidence for one expected KST slot. Never dispatch a run."""
import argparse
import json
from datetime import date, datetime, time
from pathlib import Path

from schedule_gate import KST, WINDOWS

DEADLINES = {"morning": time(8), "evening": time(18)}


def local(value):
    stamp = datetime.fromisoformat(value)
    if stamp.utcoffset() is None:
        raise ValueError("timestamp requires an offset")
    return stamp.astimezone(KST)


def measure(day, mode, report, *, observed_at, run_id=None, nominal_at=None,
            created_at=None, runner_at=None, pushed_at=None):
    """Use explicit workflow evidence only. Null indicates an unmeasured interval."""
    due = datetime.combine(date.fromisoformat(day), DEADLINES[mode], KST)
    now = local(observed_at)
    state = {"slot_date": day, "mode": mode, "deadline": due.isoformat(),
             "status": "missing" if now >= due else "pending",
             "generated_on_time": None, "pushed_on_time": None}
    if report is None:
        return state
    if report.get("mode") != mode or report.get("slot_date") != day:
        return dict(state, reason="wrong_slot")
    if not report.get("run_id") or not report.get("code_sha"):
        raise ValueError("missing execution identity")
    if run_id is not None and str(run_id) != str(report["run_id"]):
        raise ValueError("wrong workflow run")
    stamps = [nominal_at, created_at, runner_at, pushed_at]
    if any(stamps) and not run_id:
        raise ValueError("workflow timestamps require run_id")
    nominal, created, runner, pushed = [local(s) if s is not None else None for s in stamps]
    start, end = local(report["started_at"]), local(report["generated_at"])
    left, right = WINDOWS[mode]
    if start.date() != due.date() or not left <= start.time() < right:
        raise ValueError("collection started outside slot")
    ordered = [s for s in (nominal, created, runner, start, end, pushed, now) if s is not None]
    if ordered != sorted(ordered):
        raise ValueError("inconsistent evidence chronology")

    def seconds(a, b):
        return round((b - a).total_seconds(), 3) if a and b else None

    quality = report["collection_status"]
    links = report["list_sources_with_items"]
    if not isinstance(links, int) or isinstance(links, bool) or links < 0:
        raise ValueError("invalid list count")
    if quality not in ("partial", "no_lists_collected"):
        raise ValueError("unknown collection status")
    return dict(state, run_id=report["run_id"], collection_status=quality,
                status="no_lists" if not links or quality == "no_lists_collected"
                else "late" if end > due else "on_time",
                generated_on_time=end <= due,
                pushed_on_time=pushed <= due if pushed else None,
                nominal_to_created_s=seconds(nominal, created),
                created_to_runner_s=seconds(created, runner),
                nominal_to_runner_s=seconds(nominal, runner),
                runner_to_collection_s=seconds(runner, start),
                collection_s=seconds(start, end), generation_to_push_s=seconds(end, pushed),
                generation_late_s=max(0, seconds(due, end)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("day", help="expected YYYY-MM-DD")
    parser.add_argument("mode", choices=DEADLINES)
    parser.add_argument("report", type=Path, help="verified slot JSON, or JSON null for confirmed absence")
    parser.add_argument("--observed-at", default=datetime.now(KST).isoformat())
    for flag in ("run-id", "nominal-at", "created-at", "runner-at", "pushed-at"):
        parser.add_argument("--" + flag)
    args = vars(parser.parse_args())
    args["report"] = json.loads(args["report"].read_bytes())
    print(json.dumps(measure(**args), indent=2))
