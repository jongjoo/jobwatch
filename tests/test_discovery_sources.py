import json
from pathlib import Path
from urllib.parse import urlsplit
ROOT=Path(__file__).resolve().parents[1]
def test_discovery_only_providers_not_added_to_official_collector():
    cfg=json.loads((ROOT/'sources.json').read_text())
    reg=json.loads((ROOT/'discovery_sources.json').read_text())
    for p in reg['providers']:
        assert p['access']=='public_search_only'
        assert not any((urlsplit(u).hostname or '')==p['domain'] or (urlsplit(u).hostname or '').endswith('.'+p['domain']) for s in cfg['sources'] for u in s['urls'])
    assert {sid for g in reg['gap_priority'] for sid in g['sources']} <= {s['id'] for s in cfg['sources']}
def test_autoever_public_route_is_not_a_detail_or_verified_count():
    import re
    from collector import allowed
    cfg=json.loads((ROOT/'sources.json').read_text())
    s=next(s for s in cfg['sources'] if s['id']=='autoever')
    u='https://career.hyundai-autoever.com/ko/apply'
    assert u in s['urls'] and allowed(u,s)
    assert not re.search(s['detail_pattern'],u)
