import json
from pathlib import Path
from collector import detail_metadata, generic_detail_metadata, job_key
from diagnostics.finance_shadow import shinhansec_shadow
ROOT=Path(__file__).resolve().parents[1]
S={s['id']:s for s in json.loads((ROOT/'sources.json').read_text())['sources']}
def test_promoted_style_only_explicit_metadata():
    s=S['kakaostyle'];u='https://career.kakaostyle.com/job_posting/test123';j={'id':job_key(s['id'],u),'title':'백엔드 개발자 (전시 시스템)','url':u}
    html='<div><h1>백엔드 개발자 (전시 시스템)</h1><p>정규직</p><h2>다음 업무를 통해 목표를 달성해요</h2><p>Java 기반 분산 서비스의 설계와 운영을 담당합니다.</p><h2>이런 분과 함께하고 싶어요</h2><p>백엔드 개발 경력 7년 이상과 데이터 모델링 경험을 요구합니다.</p></div>'
    r={'html':html,'url':u,'error':None}
    assert generic_detail_metadata(r,j,s)['detail_status']=='detail_scope_unproven'
    a=detail_metadata(r,j,s)
    assert a['detail_status']=='matched_detail_review' and a['detail_adapter']=='kakaostyle_v1'
    assert a['experience_bound']=='minimum' and a['experience_years']==7 and a['employment']=='permanent_text'
    assert a['workplace'] is None and a['application']=='unverified'
    assert detail_metadata(r|{'html':html.replace('전시 시스템','물류 시스템')},j,s)['detail_status']=='identity_unproven'
def test_shinhansec_historical_contract_control():
    s=S['shinhansec'];u='https://recruit.shinhansec.com/recruit/view.do?annoId=4052114';j={'id':job_key(s['id'],u),'title':'ICT본부(ICT개발부) 경력직 공개채용 (뱅킹제휴)'}
    h='<div><h2>'+j['title']+'</h2><p>모집구분 경력 근무형태 계약직 모집인원 00명 마감일 2026.03.01 23:59</p><h3>모집분야</h3><p>뱅킹 업무 개발 및 운영</p><h3>지원 자격</h3><p>관련 업무경력 3년 이상</p><h3>우대 사항</h3><p>금융기관 경험</p></div>'
    m=shinhansec_shadow({'html':h,'url':u,'error':None},j,s)
    assert m['status']=='matched_detail_review' and m['employment']=='nonpermanent_or_mixed' and m['deadline']=='2026-03-01' and m['experience_years']==3 and m['application']=='unverified'
    assert shinhansec_shadow({'html':h,'url':u+'1','error':None},j,s)['status']=='identity_mismatch'
    assert shinhansec_shadow({'html':h.replace('지원 자격','공통 메뉴'),'url':u,'error':None},j,s)['status']=='detail_scope_unproven'
