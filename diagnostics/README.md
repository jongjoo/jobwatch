# Site adapter migration — preflight

This is a read-only diagnostic phase, separate from production collection and scheduled reports. The baseline is the observed production run 46840235619, 2026-12-02T17:25:53+09:00, not independent truth. Each of the 24 sources has a site profile, observed list results, up to two real historical detail cases, and a proposed adapter family. The additional Samsung affiliate routes and Hyundai Capital /apply route were observed through the public official menus; their current live results remain unverified until diagnostics run.

## Stages

1. Run the existing parser on each registered source, preserve its list errors and evidence counts. Try only explicitly observed extra public list routes. Never submit applications or log in.
2. Probe historical detail samples with the same identity rules; a changed or expired page is not automatically a parser regression. List coverage and detail matching are not active-application verification.
3. Develop separate adapters by family; compare each adapter in shadow mode against the same public pages and an independently enumerated, dated reference set. Add synthetic positive/negative fixtures and redacted metadata-only live samples. No raw response bodies or personal data are committed.
4. Promote only after identity, role, employment, region and deadline checks pass; compare recall against an independently enumerated list with a known denominator. A failed site must remain visible as unverified, not zero jobs. Never infer actual acceptance from a generic Apply button.

## Run

`python diagnostics/probe.py` checks profile/baseline consistency without network. `python diagnostics/probe.py --live --source samsung --source lg` runs a targeted probe. `python diagnostics/probe.py --live` tests all registered sources. Results go to an Actions artifact, not production data. No scheduled run is added and no existing scheduler settings are modified.
