# JobWatch

Public recruitment discovery and history collector. Runs at 07:20 and 17:20 KST using standard GitHub-hosted runners. No private APIs, paid services, credentials, or personal profiles are required.

## Data

- `data/state.json`: cumulative records keyed by source-specific job identifier. First seen, last listed, and detail-check timestamps are different from official publication dates.
- `data/latest.json`, `data/latest.md`: current run results and source audit. Unverified records are not necessarily open.
- `data/history/YYYY-MM-DD/*.json`: separate chronological run snapshots. Historical failures do not delete records.
- `data/web_discoveries.json`: supplementary public official job URLs and evidence discovered through independent web searches; reporting agent updates this index without personal details. The collector rechecks only matching registered public sources. Unconfigured sources remain manual web-review candidates.

Every run searches lists for new jobs and rotates older candidates through detail rechecks even if missing from a partial list. Expired candidates older than seven days remain archived rather than routinely rechecked when absent from lists. A link's absence is not proof of closure. New sightings are not necessarily new postings. Source patterns need live validation and overall recall is unknown.

Run locally: `pip install -r requirements.txt`, `python -m playwright install chromium`, `python -m pytest -q`, `python collector.py`.

GitHub Actions schedules are best effort. See run logs and source audits before asserting success. Do not add personal data or application materials to this public repository.
