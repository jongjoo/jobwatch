"""Keep the public runbook's stable entry points and documented cron windows aligned."""
from pathlib import Path
from zoneinfo import ZoneInfo
from datetime import datetime
from schedule_gate import CRONS, WINDOWS

ROOT = Path(__file__).resolve().parents[1]


def test_runbook_entry_points_exist():
    runbook = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    for path in ("docs/BRIEFING.md", "docs/ROADMAP.md", "sources.json", "discovery_sources.json"):
        assert path in runbook
        assert (ROOT / path).is_file()


def test_documented_collection_times_match_gate():
    runbook = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    workflow = (ROOT / ".github/workflows/collect.yml").read_text(encoding="utf-8")
    for cron in CRONS:
        minute, hour, *_ = cron.split()
        local = datetime(2026, 1, 1, int(hour), int(minute), tzinfo=ZoneInfo("UTC")).astimezone(ZoneInfo("Asia/Seoul"))
        assert local.strftime("%H:%M") in runbook
        assert f"cron: '{cron}'" in workflow
    for start, _ in WINDOWS.values():
        assert start.strftime("%H:%M") in runbook
