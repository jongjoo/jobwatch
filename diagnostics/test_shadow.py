import json
from pathlib import Path
from collector import job_key
from diagnostics.shadow import style_shadow,reference_metrics
ROOT=Path(__file__).resolve().parents[1]
S=next(s for s in json.loads((ROOT/'sources.json').read_text())['sources'] if s['id']=='kakaostyle')
URL='https://career.kakaostyle.com/job_posting/example123'
TITLE='백엔드 개발자 (전시 시스템)'
J={'id':job_key(S['id'],URL),'title':TITLE,'url':URL}
def page(title=TITLE,metadata='정규직',duties=True,required=True):
    return f'<div><h1>{title}</h1><p>{metadata}</p><h2>서비스를 소개해요</h2><p>서비스 개요 및 조직 설명입니다.</p>'+('<h2>다음 업무를 통해 목표를 달성해요</h2><p>분산 서비스의 설계 및 운영을 담당하고 시스템 안정성을 높입니다.</p>' if duties else '')+('<h2>이런 분과 함께하고 싶어요</h2><p>백엔드 개발 경력 7년 이상 및 데이터 모델링 경험을 요구합니다.</p>' if required else '')+'<h2>이런 분이라면 더욱 환영해요</h2><p>메시징 기술과 비동기 통신 설계 경험을 우대합니다.</p></div>'
def res(html,url=URL,error=None):return {'html':html,'url':url,'error':error}
def test_vendor_sections():
    x=style_shadow(res(page()),J,S)
    assert x['status']=='matched_detail_review' and x['employment']=='permanent_text'
    assert x['experience_years']==7 and x['experience_bound']=='minimum'
    assert x['application']=='unverified'
def test_wrong_role_and_id():
    assert style_shadow(res(page('백엔드 개발자 (물류 시스템)')),J,S)['status']=='identity_unproven'
    assert style_shadow(res(page(),URL+'wrong'),J,S)['status']=='identity_mismatch'
def test_scope_missing_or_hidden():
    assert style_shadow(res(page(duties=False)),J,S)['status']=='detail_scope_unproven'
    assert style_shadow(res(page(required=False)),J,S)['status']=='detail_scope_unproven'
    assert style_shadow(res('<div hidden>'+page()+'</div>'),J,S)['status']=='identity_unproven'
def test_contract_conflict_and_challenge():
    assert style_shadow(res(page(metadata='정규직 또는 계약직')),J,S)['employment']=='nonpermanent_or_mixed'
    assert style_shadow(res(page(),error='http_403'),J,S)['status']=='access_unverified'
def test_sample_metrics_not_global():
    x=reference_metrics(['a','b'],['a','c'])
    assert x['sample_recall']==.5 and x['missing']==['b'] and x['overall_recall'] is None
