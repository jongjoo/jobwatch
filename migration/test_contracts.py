import json,re
from pathlib import Path
from urllib.parse import urljoin
import pytest
from collector import allowed,job_key,extract_links,block_reason
from migration.structure import structural_evidence
ROOT=Path(__file__).resolve().parents[1]
CFG={s['id']:s for s in json.loads((ROOT/'sources.json').read_text())['sources']}
ROWS=json.loads((ROOT/'migration/registry.json').read_text())['sources']

def test_registry_covers_all_sources():
    assert {p['id'] for p in ROWS}==set(CFG)
    assert len(ROWS)==len(CFG)
    assert all(p['test_plan'] for p in ROWS)

@pytest.mark.parametrize('p',ROWS,ids=[p['id'] for p in ROWS])
def test_source_contract(p):
    s=CFG[p['id']];base=s['urls'][0]
    url=urljoin(base,p['synthetic_detail_path'])
    assert allowed(url,s) and re.search(s['detail_pattern'],url,re.I)
    # Synthetic, never a network request: title and explicit ID must be retained.
    h=f'<a href="{url}">백엔드 개발자 (경력)</a>'
    jobs=extract_links(h,base,s)
    assert len(jobs)==1 and jobs[0]['id']==job_key(s['id'],url)
    # Reject foreign origin and token-bearing URL; no fake job from shared menu.
    foreign='https://outside.example'+p['synthetic_detail_path']
    assert not extract_links(f'<a href="{foreign}">백엔드 개발자</a>',base,s)
    sep='&' if '?' in url else '?'
    assert not extract_links(f'<a href="{url}{sep}token=synthetic">백엔드 개발자</a>',base,s)
    assert not extract_links(f'<a href="{url}">지원하기</a>',base,s)
    assert structural_evidence({'html':h,'url':base,'error':'http_403'},s)['status']=='access_unverified'
    for lead in p['detail_leads']:
        assert allowed(lead['url'],s)

def test_structure_probe_no_raw_page_text_or_hidden_title():
    s=CFG['kakaostyle'];u=s['urls'][0]
    h='<div hidden><h1>백엔드 개발자</h1></div><h2>주요 업무</h2><p>private-fixture-string</p><strong>지원 자격</strong>'
    r=structural_evidence({'html':h,'url':u,'error':None},s,'백엔드 개발자')
    assert r['exact_expected_title_tags']=={}
    assert r['section_label_tags']['duties']=={'h2':1}
    assert r['section_label_tags']['required']=={'strong':1}
    assert 'private-fixture-string' not in json.dumps(r)
