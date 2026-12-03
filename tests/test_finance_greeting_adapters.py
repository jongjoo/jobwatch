import json
from pathlib import Path
from collector import detail_metadata,job_key
from diagnostics.greeting_shadow import greeting_shadow,title_only
ROOT=Path(__file__).resolve().parents[1]
S={s['id']:s for s in json.loads((ROOT/'sources.json').read_text())['sources']}
def test_lg_promotion_does_not_claim_active_or_permanent():
    s=S['lg'];u='https://careers.lg.com/apply/detail?id=1002287';j={'id':job_key('lg',u),'title':'[비즈테크아이] QMS 구축 프로젝트 PM/PL 모집 (경력)'}
    h=f'<div><div>{j["title"]}</div><p>공고 요약</p><p>지원 마감 ~ 2027.12.31 23:59까지</p><p>채용 회사 비즈테크아이</p><p>주요 업무</p><p>프로젝트 업무</p><p>필수 사항</p><p>경력 : IT 시스템 구축 프로젝트 경력 10년 이상</p><p>우대 사항</p><p>고용형태 경력 정규직 또는 기간제</p></div>'
    m=detail_metadata({'html':h,'url':u,'error':None},j,s)
    assert m['detail_status']=='matched_detail_review' and m['detail_adapter']=='lg_v1'
    assert m['employment']=='nonpermanent_or_mixed' and m['experience_years']==10 and m['application']=='unverified'
    assert m['workplace'] is None
def test_shinhan_promotion_keeps_closed_control_closed():
    s=S['shinhansec'];u='https://recruit.shinhansec.com/recruit/view.do?annoId=4052114';j={'id':job_key('shinhansec',u),'title':'ICT본부(ICT개발부) 경력직 공개채용 (뱅킹제휴)'}
    h='<div><h2>'+j['title']+'</h2><p>모집구분 경력 근무형태 계약직 모집인원 00명 마감일 2026.03.01 23:59</p><h3>모집분야</h3><p>뱅킹 업무 개발 및 운영</p><h3>지원 자격</h3><p>관련 업무경력 3년 이상</p><h3>우대 사항</h3><p>금융기관 경험</p></div>'
    m=detail_metadata({'html':h,'url':u,'error':None},j,s)
    assert m['detail_adapter']=='shinhansec_v1' and m['employment']=='nonpermanent_or_mixed' and m['deadline']=='2026-03-01'
    # Historical date; never convert a visible page into proof of current applications.
    assert m['application'] in ('unverified','deadline_passed_extension_unverified')
def test_greeting_title_trim_is_specific():
    assert title_only('Back-end Engineer (광고) IT Back-end Engineering 경력 4년 이상 정규직 CJ올리브영','oliveyoung')=='Back-end Engineer (광고)'
    assert title_only('[SDx] Backend Developer - Robot/Smart Factory SDx(스마트제조) Backend 개발 경력 3년 이상 정규직 서울/경기 2026. 12. 28, 14:59까지 D -25','autoever')=='[SDx] Backend Developer - Robot/Smart Factory'
    assert title_only('백엔드 개발자 경력 5년 이상','oliveyoung')=='백엔드 개발자 경력 5년 이상'
def test_greeting_requires_exact_title_id_and_sections():
    s=S['oliveyoung'];u='https://career.oliveyoung.com/ko/o/243825';j={'id':job_key('oliveyoung',u),'title':'Back-end Engineer (광고) IT Back-end Engineering 경력 4년 이상 정규직 CJ올리브영'}
    h='<div><span>Back-end Engineer (광고)</span><p>정규직</p><h3>주요 업무</h3><p>분산 시스템과 광고 플랫폼 서비스를 설계하고 운영합니다.</p><h3>지원 자격</h3><p>백엔드 개발 경력 4년 이상과 분산 시스템 설계 경험이 필요합니다.</p></div>'
    r={'html':h,'url':u,'error':None}
    m=greeting_shadow(r,j,s)
    assert m['status']=='matched_detail_review' and m['employment']=='permanent_text' and m['experience_years']==4 and m['application']=='unverified'
    assert greeting_shadow(r|{'url':u+'1'},j,s)['status']=='identity_mismatch'
    assert greeting_shadow(r|{'html':h.replace('(광고)','(추천)')},j,s)['status']=='identity_unproven'
    assert greeting_shadow(r|{'html':h.replace('지원 자격','메뉴')},j,s)['status']=='detail_scope_unproven'
    assert greeting_shadow(r|{'html':'<div hidden>'+h+'</div>'},j,s)['status']=='identity_unproven'
