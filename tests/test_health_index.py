import json

import pytest

from health_index import build_health, git_blob_sha, write_health


def snapshot(mode="morning", run="10", day="2026-12-17"):
    hour = "05" if mode == "morning" else "15"
    return {"mode": mode, "slot_date": day if mode != "manual" else None,
            "started_at": f"{day}T{hour}:20:00+09:00",
            "generated_at": f"{day}T{hour}:30:00+09:00",
            "run_id": run, "code_sha": "abc", "collection_status": "partial",
            "source_count": 25, "list_sources_with_items": 16,
            "source_link_coverage": .64, "priority_detail_eligible": 51,
            "priority_detail_attempt_count": 34, "priority_detail_matched_count": 13,
            "overall_recall": None,
            "candidates": [{"title": "DO NOT PROJECT CANDIDATE CONTENT"}] * 1000,
            "audits": [{"source": "demo", "identified": 0,
                        "health": {"status": "restricted", "retry": None},
                        "errors": ["internal error text"]}],
            "detail_queue_audits": [{"source": "demo", "core_eligible": 12,
                                     "core_planned": 5, "core_attempted": 0}]}


def dump(root, filename, value):
    p = root / filename
    p.write_text(json.dumps(value), encoding="utf-8")
    return p


def test_projection_exact_blob_and_metrics_without_candidates(tmp_path):
    report = snapshot()
    idx = dump(tmp_path, "report_index.json", report)
    dump(tmp_path, "report_morning.json", report)
    result = write_health(tmp_path, "10", "abc", "morning")
    assert result["latest"]["blob_sha"] == git_blob_sha(idx.read_bytes())
    assert result["slots"]["morning"] == result["latest"]
    assert result["slots"]["evening"]["status"] == "missing"
    assert result["latest"]["metrics"]["overall_recall"] is None
    assert result["latest"]["metrics"]["priority_detail_matched_count"] == 13
    assert result["sources"][0]["core_attempted"] == 0
    assert result["sources"][0]["status"] == "restricted"
    raw = (tmp_path / "health.json").read_text()
    assert "DO NOT PROJECT" not in raw and "internal error text" not in raw
    assert len(raw.encode()) < len(idx.read_bytes()) / 5


def test_manual_run_preserves_previous_slot_metadata_and_missing_not_success(tmp_path):
    dump(tmp_path, "report_index.json", snapshot("manual", "11"))
    dump(tmp_path, "report_morning.json", snapshot(day="2026-12-16"))
    (tmp_path / "report_evening.json").write_text("{broken")
    h = write_health(tmp_path, "11", "abc", "manual")
    assert h["latest"]["identity"]["mode"] == "manual"
    assert h["slots"]["morning"]["identity"]["slot_date"] == "2026-12-16"
    assert h["slots"]["evening"]["status"] == "invalid"


def test_mismatched_run_and_slot_never_overwrite_previous_health(tmp_path):
    old = dump(tmp_path, "health.json", {"previous": True})
    before = old.read_bytes()
    dump(tmp_path, "report_index.json", snapshot())
    dump(tmp_path, "report_morning.json", snapshot(run="9"))
    with pytest.raises(ValueError, match="current execution"):
        write_health(tmp_path, "9", "abc", "morning")
    with pytest.raises(ValueError, match="current execution"):
        write_health(tmp_path, "10", "wrong-revision", "morning")
    with pytest.raises(ValueError, match="report and index differ"):
        write_health(tmp_path, "10", "abc", "morning")
    assert old.read_bytes() == before


def test_wrong_mode_and_no_lists_are_not_promoted(tmp_path):
    report = snapshot() | {"collection_status": "no_lists_collected",
                            "list_sources_with_items": 0, "source_link_coverage": 0}
    dump(tmp_path, "report_index.json", report)
    dump(tmp_path, "report_morning.json", report)
    dump(tmp_path, "report_evening.json", snapshot("manual"))
    h = write_health(tmp_path, "10", "abc", "morning")
    assert h["latest"]["identity"]["collection_status"] == "no_lists_collected"
    assert h["slots"]["evening"]["status"] == "invalid"


def test_invalid_latest_fails_closed(tmp_path):
    dump(tmp_path, "report_index.json", [])
    with pytest.raises(ValueError, match="unavailable"):
        build_health(tmp_path)
