import json
from pathlib import Path
from diagnostics.probe import check_profiles

ROOT=Path(__file__).resolve().parents[1]
def load(p):return json.loads((ROOT/p).read_text(encoding='utf-8'))
def test_all_registered_sources_have_diagnostics():
    cfg=load('sources.json')
    assert check_profiles(cfg,load('diagnostics/site_profiles.json'),load('diagnostics/baseline.json'))==len(cfg['sources'])

def test_baseline_not_independent_truth():
    b=load('diagnostics/baseline.json')
    assert b['origin']=='observed production run; not independent ground truth'
    assert b['run_id'] and b['generated_at']
    assert all(len(x['detail_sample'])<=2 for x in b['sources'])

def test_new_routes_are_diagnostic_only():
    cfg=load('sources.json')
    cap=next(x for x in cfg['sources'] if x['id']=='hyundaicapital')
    profile=next(x for x in load('diagnostics/site_profiles.json')['profiles'] if x['id']=='hyundaicapital')
    assert 'https://career.hyundaicapital.com/apply' in profile['additional_urls']
    assert 'https://career.hyundaicapital.com/apply' not in cap['urls']
