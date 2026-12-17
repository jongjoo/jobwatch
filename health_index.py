"""Lossless operational projection of report metadata; no job content or new observations."""
import argparse
import hashlib
import json
from pathlib import Path

SCHEMA_VERSION = 1
IDENTITY = ("mode", "slot_date", "started_at", "generated_at", "run_id",
            "code_sha", "trigger", "collection_status")
METRICS = ("source_count", "list_sources_with_items", "sources_with_any_list_evidence",
           "source_link_coverage", "priority_detail_eligible",
           "priority_detail_planned_count", "priority_detail_attempt_count",
           "priority_detail_matched_count", "detail_planned_count",
           "detail_attempt_count", "detail_matched_count", "detail_match_rate",
           "first_detail_eligible", "first_detail_attempt_count",
           "first_detail_matched_count", "new_detail_check_count",
           "existing_detail_recheck_count", "stored_job_count", "stored_related_count",
           "overall_recall")


def git_blob_sha(raw):
    """Fingerprint exact file bytes as a Git SHA-1 blob, not the collector revision."""
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def load_snapshot(path, expected_mode=None):
    """Available means readable, not fresh, complete, or successfully delivered."""
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return {"status": "missing"}, None
    except OSError:
        return {"status": "unreadable"}, None
    try:
        data = json.loads(raw)
        if not isinstance(data, dict) or data.get("mode") not in ("morning", "evening", "manual"):
            raise ValueError("invalid mode")
        if expected_mode and data["mode"] != expected_mode:
            raise ValueError("wrong slot mode")
        if not all(isinstance(data.get(k), str) and data[k] for k in
                   ("started_at", "generated_at", "collection_status")):
            raise ValueError("missing metadata")
    except (ValueError, TypeError, UnicodeError):
        return {"status": "invalid", "blob_sha": git_blob_sha(raw)}, None
    return ({"status": "available", "blob_sha": git_blob_sha(raw),
             "identity": {k: data.get(k) for k in IDENTITY},
             "metrics": {k: data.get(k) for k in METRICS}}, data)


def _source_rows(data):
    queues = {q["source"]: q for q in data.get("detail_queue_audits", [])
              if isinstance(q, dict) and "source" in q}
    rows = []
    for audit in data.get("audits", []):
        if not isinstance(audit, dict) or "source" not in audit:
            continue
        h = audit.get("health") or {}
        retry = h.get("retry") or {}
        q = queues.get(audit["source"], {})
        rows.append({
            "source": audit["source"], "name": audit.get("name"),
            "status": h.get("status"), "identified": audit.get("identified"),
            "baseline_count": h.get("baseline_count"), "baseline_samples": h.get("baseline_samples"),
            "count_ratio": h.get("count_ratio"), "retry_status": retry.get("status"),
            "route_drop_count": len(h.get("route_drops") or []),
            "missing_route_count": len(h.get("missing_routes") or []),
            "unvisited_route_count": len(audit.get("configured_routes_unvisited") or []),
            "list_observation_count": audit.get("list_observation_count"),
            "error_count": len(audit.get("errors") or []),
            **{k: q.get(k) for k in ("eligible", "planned", "attempted",
                                       "core_eligible", "core_planned", "core_attempted")}
        })
    return rows


def build_health(root):
    latest, data = load_snapshot(root / "report_index.json")
    if data is None:
        raise ValueError("latest report index unavailable")
    slots = {mode: load_snapshot(root / f"report_{mode}.json", mode)[0]
             for mode in ("morning", "evening")}
    return {"schema_version": SCHEMA_VERSION,
            "generated_at": data["generated_at"],
            "latest": latest, "slots": slots,
            "source_health_counts": data.get("source_health_counts"),
            "detail_failure_counts": data.get("detail_failure_counts"),
            "recovered_sources": data.get("recovered_sources"),
            "sources": _source_rows(data)}


def write_health(root, run_id, code_sha, mode):
    health = build_health(root)
    identity = health["latest"]["identity"]
    if (identity["run_id"], identity["code_sha"], identity["mode"]) != (run_id, code_sha, mode):
        raise ValueError("health source is not current execution")
    if mode in ("morning", "evening"):
        slot = health["slots"][mode]
        if slot["status"] != "available" or slot["blob_sha"] != health["latest"]["blob_sha"]:
            raise ValueError("scheduled report and index differ")
    path = root / "health.json"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(health, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)
    return health


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--output", type=Path, default=Path("data"))
    p.add_argument("--run-id", required=True)
    p.add_argument("--code-sha", required=True)
    p.add_argument("--mode", choices=("manual", "morning", "evening"), required=True)
    args = p.parse_args()
    write_health(args.output, args.run_id, args.code_sha, args.mode)
