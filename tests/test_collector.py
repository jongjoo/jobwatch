import json
from datetime import datetime
from zoneinfo import ZoneInfo

import collector
from pathlib import Path
from collector import extract_links, detail_metadata, merge_state, job_key, block_reason, next_links, canonical

C=json.loads((Path(__file__).parents[1]/'sources.json').read_text())
S={s['id']:s for s in C['sources']}

def test_samsung_link_identity():
    u=S['samsung']['urls'][0]
    h='<a href="/hr/?no=23547">경력사원 채용(AI·IT)</a><a href="/hr/?no=23548">경력사원 채용(AI·IT)</a><a href="/hr/?ty=B">채용공고</a>'
    out=extract_links(h,u,S['samsung'])
    assert len(out)==2 and len({j['id'] for j in out})==2 and all(j['related'] for j in out)

def test_kofia_mobile_dedup():
    assert job_key('kofia','https://www.kofia.or.kr/brd/m_96/view.do?seq=12345')==job_key('kofia','https://m.kofia.or.kr/brd/m_33/view.do?seq=12345')

def test_unknown_query_identity_preserved():
    assert canonical('https://example.com/detail?annoId=1')!=canonical('https://example.com/detail?annoId=2')

def test_block_detection():
    assert block_reason(403,'지원하기')=='http_403'
    assert block_reason(200,'Please verify you are human')=='challenge_or_block'
    assert block_reason(200,'채용 공고') is None

def job():
    u='https://career.kakaopaysec.com/job_posting/abc123'
    return {'id':job_key('kakaopaysec',u),'url':u,'title':'백엔드 개발자 시니어','listed':True,'related':True}
def res(h,u=None):return {'html':h,'url':u or job()['url'],'error':None,'status':200}

def test_common_template_not_validated():
    h='<main><h1>채용 공고</h1>지원하기 공고마감 백엔드 개발자 시니어</main>'
    assert detail_metadata(res(h),job(),S['kakaopaysec'])['detail_status']=='identity_unproven'

def test_redirect_not_validated():
    assert detail_metadata(res('<h1>백엔드 개발자 시니어</h1>','https://career.kakaopaysec.com/invalid'),job(),S['kakaopaysec'])['detail_status']=='identity_mismatch'

def test_permanent_not_live_proof(monkeypatch):
    h='<main><h1>백엔드 개발자 시니어</h1>고용형태: 정규직. 경력 7년 이상. 업무 Java Spring Kafka Kubernetes 기반 시스템 개발 및 운영. 지원기간 2026.11.25 ~ 2026.12.07 17:00. 신규 플랫폼 설계 및 운영 개선을 담당합니다. 지원하기</main>'
    kst = ZoneInfo("Asia/Seoul")
    for hour, minute, expected in (
        (16, 59, "unverified"),
        (17, 0, "deadline_passed_extension_unverified"),
    ):
        current = datetime(2026, 12, 7, hour, minute, tzinfo=kst)
        monkeypatch.setattr(collector, "now", lambda current=current: current)
        result = detail_metadata(res(h), job(), S["kakaopaysec"])
        assert result["detail_status"] == "matched_detail_review"
        assert result["employment"] == "permanent_text"
        assert result["deadline"] == "2026-12-07"
        assert result["application"] == expected
        assert result["review_needed"]

def test_contract_conflict():
    h='<article><h1>백엔드 개발자 시니어</h1>계약직 채용, 평가 후 정규직 전환. 업무 Java Spring Kafka Kubernetes 기반 시스템 개발 및 운영. 경력 7년 이상. 개발 및 운영 기술 설계 개발 협업 지원하기.</article>'
    assert detail_metadata(res(h),job(),S['kakaopaysec'])['employment']=='nonpermanent_or_mixed'

def test_no_closure_on_failure():
    j=job()|{'detail_status':'matched_detail_review','detail_hash':'abc','employment':'permanent_text'}
    s,events=merge_state({},[j],'t1');assert len(events)==1
    t,events=merge_state(s,[],'t2');assert j['id'] in t['jobs'] and not events

def test_duplicate_notification_and_recovery():
    j=job()|{'detail_status':'unverified'}
    s,e=merge_state({},[j],'t1');assert e[0]['event']=='first_discovered'
    s,e=merge_state(s,[j],'t2');assert not e and s['jobs'][j['id']]['first_seen']=='t1'
    s,e=merge_state(s,[j|{'detail_status':'matched_detail_review','detail_hash':'x'}],'t3');assert e[0]['event']=='detail_recovered'

def test_previous_evidence_not_current():
    j=job()|{'detail_status':'matched_detail_review','detail_hash':'abc','employment':'permanent_text','deadline':'2026-12-07'}
    s,e=merge_state({},[j],'t1');s,e=merge_state(s,[job()|{'detail_status':'unverified'}],'t2')
    v=s['jobs'][j['id']];assert v['detail_status']=='unverified' and v['previous_verified']['employment']=='permanent_text' and v.get('employment') is None

def test_only_follow_observed_same_source_next_links():
    b=S['kofia']['urls'][0];h='<a href="?page=2">2</a><a href="https://bad.example/?page=2">다음</a>'
    assert next_links(h,b,S['kofia'])==[b+'?page=2']

def test_external_detail_rejected():
    h='<a href="https://bad.example/job_posting/abc">백엔드 개발자</a>'
    assert extract_links(h,S['kakaopaysec']['urls'][0],S['kakaopaysec'])==[]

def test_seed_not_newly_posted():
    j=job()|{'listed':False,'detail_status':'unverified'}
    s,e=merge_state({},[j],'t1');assert e[0]['event']=='seed_first_checked' and s['jobs'][j['id']]['last_seen'] is None
    s,e=merge_state(s,[job()|{'detail_status':'unverified'}],'t2');assert e[0]['event']=='first_list_discovery'

def test_previous_evidence_retained_through_multiple_failures():
    j=job()|{'detail_status':'matched_detail_review','detail_hash':'abc','employment':'permanent_text'}
    s,e=merge_state({},[j],'t1');s,e=merge_state(s,[job()|{'detail_status':'unverified'}],'t2');s,e=merge_state(s,[job()|{'detail_status':'unverified'}],'t3')
    assert s['jobs'][j['id']]['previous_verified']['employment']=='permanent_text'

def test_recheck_missing_existing_candidate():
    from collector import carry_watchlist
    from datetime import date
    oldjob=job()|{'source':'kakaopaysec','source_name':'카카오페이증권','group':'금융','deadline':'2026-12-07','first_seen':'t1'}
    out=carry_watchlist({'jobs':{oldjob['id']:oldjob}}, {}, S, date(2026,12,2))
    assert out[oldjob['id']]['listed'] is False and out[oldjob['id']]['discovery']=='history_recheck'
    assert 'deadline' not in out[oldjob['id']]

def test_old_expired_job_not_rechecked_but_retained():
    from collector import carry_watchlist
    from datetime import date
    oldjob=job()|{'source':'kakaopaysec','deadline':'2026-11-20','first_seen':'t1'}
    old={'jobs':{oldjob['id']:oldjob}}
    assert carry_watchlist(old,{},S,date(2026,12,2))=={}
    state,events=merge_state(old,[],'t2')
    assert oldjob['id'] in state['jobs'] and not events

def test_first_discovery_before_rotating_old_rechecks():
    from collector import prioritize_jobs
    a=job()|{'id':'a'};b=job()|{'id':'b'};c=job()|{'id':'c'};d=job()|{'id':'d'}
    old={'jobs':{'b':{'last_detail_attempt_at':'2026-12-02'},'c':{'last_detail_attempt_at':'2026-12-01'}}}
    assert [x['id'] for x in prioritize_jobs([a,b,c,d],old)]==['a','d','c','b']

def test_not_attempted_does_not_erase_rotation_timestamp():
    j=job()|{'detail_status':'matched_detail_review','detail_checked_at':'t1','detail_hash':'abc'}
    s,e=merge_state({},[j],'t1')
    s,e=merge_state(s,[job()|{'detail_status':'not_attempted'}],'t2')
    assert s['jobs'][j['id']]['last_detail_attempt_at']=='t1'


def test_kakao_alphanumeric_detail_id():
    s=S['kakao']
    u='https://careers.kakao.com/jobs/S-4757?company=SUBSIDIARY&page=1'
    h='<a href="'+u+'">백엔드 개발자(공간정보 시스템 개발)</a>'
    jobs=extract_links(h,s['urls'][0],s)
    assert len(jobs)==1
    assert job_key('kakao',u)==job_key('kakao','https://careers.kakao.com/jobs/S-4757')

def test_public_json_explicit_url_only():
    from collector import json_job_links
    s=S['naver']
    payload={'jobs':[
        {'annoSubject':'백엔드 개발자','jobDetailLink':'https://recruit.navercorp.com/rcrt/view.do?annoId=300001&lang=ko'},
        {'annoSubject':'서버 개발자','annoId':300002},
        {'annoSubject':'서버 개발자','jobDetailLink':'https://outside.example/rcrt/view.do?annoId=300003'},
        {'annoSubject':'서버 개발자','jobDetailLink':'https://recruit.navercorp.com/rcrt/view.do?annoId=300004&token=private'}
    ]}
    items=json_job_links(payload,s['urls'][0],s)
    assert len(items)==1 and items[0]['id']=='naver:300001'

def test_repeated_page_fingerprint_order_independent():
    from collector import page_fingerprint
    assert page_fingerprint([{'id':'a'},{'id':'b'}])==page_fingerprint([{'id':'b'},{'id':'a'}])
    assert page_fingerprint([{'id':'a'}])!=page_fingerprint([{'id':'b'}])

def test_generic_contract_interview_in_permanent_job():
    h='<main><h1>백엔드 개발자 시니어</h1>고용형태: 정규직 경력 7년 이상. 업무 Java Spring Kafka Kubernetes 기반 시스템 개발 및 운영. 지원자격 설계 경험. 전형 절차 (정규직) 면접 (계약직) 면접. 지원하기</main>'
    assert detail_metadata(res(h),job(),S['kakaopaysec'])['employment']=='permanent_text'

def test_foreign_country_not_korean_candidate():
    from json import dumps
    d={'@type':'JobPosting','title':'백엔드 개발자 시니어','url':job()['url'],'description':'Job duties and qualifications. Backend design and implementation, system operations and distributed systems experience.','jobLocation':{'address':{'addressCountry':'US','addressLocality':'Seattle'}}}
    h='<script type="application/ld+json">'+dumps(d)+'</script>'
    assert detail_metadata(res(h),job(),S['kakaopaysec'])['geography']=='outside_korea'

def test_h4_heading_detail_scope():
    h='<div><h4>백엔드 개발자 시니어</h4><p>정규직 경력 7년 이상</p><h5>주요 업무</h5>Java Spring Kafka Kubernetes 기반 시스템 개발 및 운영. 기술 설계와 개발 협업.<h5>지원 자격</h5>경력 7년 이상 분산 시스템 운영 경험.</div>'
    assert detail_metadata(res(h),job(),S['kakaopaysec'])['detail_status']=='matched_detail_review'


def test_normal_browser_response_origin_is_not_publishable_token_url():
    from collector import same_source_origin, allowed
    s=S['naver']
    u='https://recruit.navercorp.com/rcrt/loadJobList.do?_csrf=example'
    assert same_source_origin(u,s) and not allowed(u,s)
    assert not same_source_origin('https://unrelated.example/rcrt/loadJobList.do',s)

def test_explicit_non_anchor_job_link():
    from collector import diagnostic_counts
    s=S['lg'];u=s['urls'][0]
    h='<button data-href="/apply/detail?id=1002457">서버 개발자</button>'
    assert len(extract_links(h,u,s))==1
    assert diagnostic_counts(h,u,s)['non_anchor_matches']==1

def test_recruiter_new_career_path_and_kb_group():
    s=S['shinhanbank'];h='<a href="/career/jobs/127249">경력 IT 개발자</a>'
    assert len(extract_links(h,s['urls'][0],s))==1
    s=S['kbfg'];h='<a href="/apply/926">IT본부 시스템 개발 및 운영</a>'
    assert len(extract_links(h,s['urls'][0],s))==1

def test_hash_ignores_daily_count_but_not_deadline():
    from collector import stable_detail_hash
    assert stable_detail_hash('D-4 조회수 133 업무 개발 마감 2026.12.07')==stable_detail_hash('D-3 조회수 214 업무 개발 마감 2026.12.07')
    assert stable_detail_hash('업무 개발 마감 2026.12.07')!=stable_detail_hash('업무 개발 마감 2026.12.08')

def test_hash_version_migration_is_not_changed_event():
    j=job()|{'detail_status':'matched_detail_review','detail_hash':'old'}
    old,_=merge_state({},[j],'t1')
    _,events=merge_state(old,[j|{'detail_hash':'new','detail_hash_version':2}],'t2')
    assert not events

def test_first_list_discovery_not_lost_by_detail_recovery():
    j=job()|{'listed':False,'detail_status':'unverified'}
    old,_=merge_state({},[j],'t1')
    _,events=merge_state(old,[job()|{'detail_status':'matched_detail_review','detail_hash':'abc'}],'t2')
    assert {e['event'] for e in events}=={'detail_recovered','first_list_discovery'}


def test_card_title_drops_kakao_metadata():
    s=S['kakao']
    h='<a href="/jobs/S-4757">백엔드 개발자(공간정보 시스템 개발) 영입마감일 영입종료시 근무지 회사정보 카카오모빌리티 직원유형 정규직</a>'
    assert extract_links(h,s['urls'][0],s)[0]['title']=='백엔드 개발자(공간정보 시스템 개발)'

def test_card_nested_heading_preferred():
    s=S['woorifis']
    h='<a href="/job_posting/example"><h3>시스템 개발 및 운영</h3>경력 정규직 상암</a>'
    assert extract_links(h,s['urls'][0],s)[0]['title']=='시스템 개발 및 운영'

def test_toss_vendor_section_labels():
    s=S['toss'];u='https://toss.im/career/job-detail?job_id=4076131003'
    j={'id':job_key('toss',u),'url':u,'title':'Server Developer (Platform) 토스인슈어런스'}
    h='<div><h1>Server Developer (Platform)</h1><p>정규직</p>합류하면 함께할 업무예요 보험 시스템 설계 및 개발, Java Spring Kafka 분산 시스템 운영. 이런 분과 함께하고 싶어요 Kotlin 및 시스템 설계 경험, 장애 분석과 품질 개선 경험을 갖춘 분.</div>'
    assert detail_metadata({'html':h,'url':u,'error':None,'status':200},j,s)['detail_status']=='matched_detail_review'


def test_public_card_fallback_requires_listing_context():
    from collector import public_card_candidate,card_discovery_title,observed_navigation_job
    n=S['naver']
    title='[NAVER] 백엔드 개발자 (경력)'
    ctx=title+' 모집 부서 Tech 모집 분야 Backend 모집 기간 2026.12.01 ~ 2026.12.15 근로 조건 정규'
    assert public_card_candidate(title,ctx,n)
    assert not public_card_candidate('로그인 후 지원하기',ctx,n)
    assert not public_card_candidate('백엔드 개발자', '메뉴',n)
    assert card_discovery_title(ctx,n)==title
    j=observed_navigation_job(title,'https://recruit.navercorp.com/rcrt/view.do?annoId=300001&lang=ko',n['urls'][0],n)
    assert j['id']=='naver:300001' and j['discovery']=='public_card_navigation'
    assert observed_navigation_job(title,'https://recruit.navercorp.com/rcrt/list.do',n['urls'][0],n) is None
    assert observed_navigation_job(title,'https://recruit.navercorp.com/rcrt/view.do?annoId=300001&token=secret',n['urls'][0],n) is None

def test_samsung_card_fallback():
    from collector import public_card_candidate
    s=S['samsung']
    title='삼성생명 플랫폼 개발 경력사원 채용'
    assert public_card_candidate(title,title+' 2026.11.25 ~ 2026.12.07',s)
    assert not public_card_candidate('입사지원',title+' 2026.11.25 ~ 2026.12.07',s)

def test_vendor_detail_ids():
    s=S['hyundaicapital']
    h='<a href="/jobs/RC20260828033757">시스템 개발</a>'
    j=extract_links(h,s['urls'][0],s)
    assert j[0]['id']=='hyundaicapital:RC20260828033757'
    assert job_key('hanwha','https://www.hanwhain.com/apply/recruit/detail?rtSeq=20002')==job_key('hanwha','https://www.hanwhain.com/portal/apply/recruit/detail?rtSeq=20002')

def test_unknown_current_geo_retains_prior_exclusion():
    from collector import previous_geography
    assert previous_geography({'geography':'unknown','previous_verified':{'geography':'outside_korea'}})=='outside_korea'


def test_public_card_browser_navigation():
    # Local browser routing only: exercises Playwright click without a live site,
    # application, login, or outbound connection.
    import pytest
    from playwright.sync_api import sync_playwright
    from collector import Fetcher
    source=S['naver'];base=source['urls'][0]
    detail='https://recruit.navercorp.com/rcrt/view.do?annoId=300001&lang=ko'
    title='백엔드 개발자 (경력)'
    html='<ul><li><a href="#" onclick="location.href='+repr(detail)+';return false;">'+title+'</a><span>모집 부서 Tech 모집 기간 2026.12.01 ~ 2026.12.15 근로 조건 정규</span></li><li><button onclick="location.href=\'/apply\'">지원하기</button></li></ul>'
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True)
        try:
            page=browser.new_page()
            paths=[]
            def route(r):
                paths.append(r.request.url)
                r.fulfill(status=200,content_type='text/html; charset=utf-8',body=html if r.request.url==base else '<h1>백엔드 개발자 (경력)</h1>')
            page.route('**/*',route)
            page.goto(base)
            jobs,attempted,eligible=Fetcher().click_public_cards(page,source,base)
            assert len(jobs)==1 and jobs[0]['id']=='naver:300001'
            assert attempted==eligible==1
            assert not any('/apply' in u for u in paths)
        finally:
            browser.close()


def test_samsung_list_evidence_not_fake_detail_link():
    from collector import listing_observation
    s=S['samsung']; title='삼성생명 플랫폼 개발 경력사원 채용'
    context=title+' 경력 2026.11.25 ~ 2026.12.07'
    o=listing_observation(title,context,s['urls'][0],s,title+' 모집직무 디지털플랫폼 개발')
    assert o['detail_url'] is None and o['application']=='unverified'
    assert o['status']=='visible_dialog_title_matched_review'
    assert o['deadline']=='2026-12-07'
    assert listing_observation(title,context,s['urls'][0],s,'다른회사 채용 모집직무')['status']=='list_only'
    assert listing_observation(title,title,s['urls'][0],s) is None

def test_priority_preserves_broad_recruitment_but_defers_interns():
    from collector import candidate_priority,prioritize_jobs
    a=job()|{'id':'a','title':'[2027 채용연계형 인턴십] 백엔드 개발'}
    b=job()|{'id':'b','title':'삼성생명 경력사원 채용(플랫폼, 자산운용)'}
    d=job()|{'id':'d','title':'백엔드 개발자'}
    assert candidate_priority(a)==3 and candidate_priority(b)<3
    assert [j['id'] for j in prioritize_jobs([a,b,d],{})]==['d','b','a']

def test_lg_list_title_strips_presentation_metadata():
    s=S['lg']
    h='<a href="/apply/detail?id=1002063">[LG CNS] 클라우드 데이터센터 구축/운영 분야 모집(경력) 상시 경력</a>'
    assert extract_links(h,s['urls'][0],s)[0]['title']=='[LG CNS] 클라우드 데이터센터 구축/운영 분야 모집(경력)'

def test_finance_company_direct_list_paths():
    s=S['shinhansec']
    h='<a href="/recruit/view.do?annoId=4175950">시스템 개발 경력직</a>'
    assert len(extract_links(h,s['urls'][0],s))==1
    s=S['bnksec']
    assert len(extract_links('<a href="/ko/o/243813">IT 개발 경력</a>',s['urls'][0],s))==1


def test_samsung_duplicate_observations_and_index_correlation():
    from collector import listing_observation,reconcile_list_observations
    s=S['samsung'];title='삼성생명 경력사원 채용(플랫폼, 자산운용, CPC, 경영지원, CISO)'
    period=' 2026. 11. 25 ~ 2026. 12. 07'
    a=listing_observation(title+' 경력',title+period,s['urls'][0],s)
    b=listing_observation(title+' 경력'+period,title+period,s['urls'][2],s)
    e={'company':'삼성생명','title':'경력사원 채용(플랫폼, 자산운용, CPC, 경영지원, CISO)','deadline':'2026-12-07','url':'https://www.samsungcareers.com/hr/?no=23547'}
    items,ledger=reconcile_list_observations([a,b],[e],{},'t1')
    assert len(items)==1 and len(items[0]['list_urls'])==2
    assert items[0]['index_correlated_url']==e['url'] and items[0]['detail_url'] is None and items[0]['application']=='unverified'
    items2,ledger2=reconcile_list_observations([b],[e],ledger,'t2')
    assert items2[0]['first_seen']=='t1' and items2[0]['last_seen']=='t2'
    assert len(reconcile_list_observations([],[],ledger2,'t3')[1])==1

def test_samsung_correlation_rejects_wrong_company_or_deadline():
    from collector import listing_observation,reconcile_list_observations
    s=S['samsung'];title='삼성생명 경력사원 채용(플랫폼)'
    o=listing_observation(title,title+' 2026.11.25 ~ 2026.12.07',s['urls'][0],s)
    e={'company':'삼성화재','title':'경력사원 채용(플랫폼)','deadline':'2026-12-07','url':'https://www.samsungcareers.com/hr/?no=23547'}
    items,_=reconcile_list_observations([o],[e],{},'t1')
    assert 'index_correlated_url' not in items[0]
    e['company']='삼성생명';e['deadline']='2026-12-08'
    items,_=reconcile_list_observations([o],[e],{},'t1')
    assert 'index_correlated_url' not in items[0]


def test_kbds_language_redirect_preserves_historical_identity():
    en='https://kbds.career.greetinghr.com/en/o/246019'
    ko='https://kbds.career.greetinghr.com/ko/o/246019'
    assert job_key('kbds',en)==job_key('kbds',ko)=='kbds:'+en
    assert job_key('kbds',ko)!=job_key('kbds','https://kbds.career.greetinghr.com/ko/o/246020')

def test_toss_subposition_identity_is_not_parent():
    parent='https://toss.im/career/job-detail?job_id=4071141003'
    child='https://toss.im/career/job-detail?job_id=4521687003'
    assert job_key('toss',parent+'&company=토스뱅크&sub_position_id=4521687003')==job_key('toss',child)
    assert job_key('toss',parent)!=job_key('toss',child)
    assert job_key('toss',parent+'&company=토스뱅크&detailedPosition=Platform')!=job_key('toss',parent+'&company=토스플레이스&detailedPosition=Platform')
    assert job_key('toss',parent+'&company=토스뱅크&detailedPosition=Product')!=job_key('toss',parent+'&company=토스뱅크&detailedPosition=Platform')

def test_toss_bilingual_title_matching_still_requires_correct_id():
    s=S['toss'];u='https://toss.im/career/job-detail?job_id=4076131003'
    j={'id':job_key('toss',u),'url':u,'title':'서버 개발자 (Platform/Product)'}
    h='<article><h1>Server Developer (Platform/Product)</h1><p>정규직</p>주요 업무 Java Spring Kafka Kubernetes 기반 보험 시스템 설계와 운영. 지원 자격 경력 7년 이상 분산 시스템 운영 경험.</article>'
    assert detail_metadata({'html':h,'url':u,'error':None,'status':200},j,s)['detail_status']=='matched_detail_review'
    assert detail_metadata({'html':h,'url':u.replace('4076131003','4521687003'),'error':None,'status':200},j,s)['detail_status']=='identity_mismatch'

def test_fixed_term_english_listing_deprioritized():
    from collector import candidate_priority
    assert candidate_priority({'title':'Private 클라우드 운영 및 관리 Experienced 5 years or more Fixed-term contract KB데이타시스템'})==3


def test_unattempted_and_broad_new_before_known_backend():
    from collector import prioritize_jobs
    new=job()|{'id':'new','title':'삼성생명 경력사원 채용(IT, 디지털)'}
    queued=job()|{'id':'queued','title':'서버 개발자'}
    old=job()|{'id':'old','title':'백엔드 개발자'}
    known={'jobs':{'queued':{'detail_status':'not_attempted'},'old':{'last_detail_attempt_at':'2026-12-03'}}}
    assert [j['id'] for j in prioritize_jobs([old,new,queued],known)]==['queued','new','old']

def test_skipped_detail_is_not_a_recovery():
    matched=job()|{'detail_status':'matched_detail_review','detail_hash':'x','detail_checked_at':'t1'}
    state,_=merge_state({},[matched],'t1')
    state,events=merge_state(state,[job()|{'detail_status':'not_attempted'}],'t2')
    assert not events and state['jobs'][matched['id']]['last_real_detail_status']=='matched_detail_review'
    state,events=merge_state(state,[matched|{'detail_checked_at':'t3'}],'t3')
    assert not events

def test_real_failure_followed_by_skip_then_recovery():
    matched=job()|{'detail_status':'matched_detail_review','detail_hash':'x','detail_checked_at':'t1'}
    state,_=merge_state({},[matched],'t1')
    state,_=merge_state(state,[job()|{'detail_status':'identity_unproven','detail_checked_at':'t2'}],'t2')
    state,_=merge_state(state,[job()|{'detail_status':'not_attempted'}],'t3')
    _,events=merge_state(state,[matched|{'detail_checked_at':'t4'}],'t4')
    assert [e['event'] for e in events]==['detail_recovered']

def test_first_success_after_unattempted_is_first_verification():
    state,_=merge_state({},[job()|{'detail_status':'not_attempted'}],'t1')
    _,events=merge_state(state,[job()|{'detail_status':'matched_detail_review','detail_hash':'x'}],'t2')
    assert [e['event'] for e in events]==['detail_first_verified']

def test_list_only_event_dedup_and_never_active():
    from collector import list_discovery_events, reconcile_list_observations, listing_observation
    source=S['samsung']
    title='삼성생명 플랫폼 개발 경력사원 채용'
    o=listing_observation(title,title+' 2026.12.01 ~ 2026.12.15',source['urls'][0],source)
    first,ledger=reconcile_list_observations([o,o],[],{},'t1')
    events=list_discovery_events(first,{},'t1')
    assert len(events)==1 and events[0]['event']=='first_list_only_discovery'
    assert events[0]['application']=='unverified' and events[0]['url']==source['urls'][0]
    later,_=reconcile_list_observations([o],[],ledger,'t2')
    assert list_discovery_events(later,ledger,'t2')==[]


def test_static_samsung_relationship_card_without_deeplink():
    from collector import static_list_observations
    s=S['samsung']; u='https://www.samsungcareers.com/subsid/detail/E21'
    h='<section><h2>삼성화재</h2><ul><li><a href="/my/">삼성화재 경력사원 채용(IT보안) 경력 2026. 12. 03 ~ 2026. 12. 07</a><p>D- 3 정보보호 정책 모의 해킹 보안 아키텍트</p></li></ul></section>'
    obs=static_list_observations({'url':u,'html':h,'error':None},s)
    assert len(obs)==1 and obs[0]['title']=='삼성화재 경력사원 채용(IT보안)'
    assert obs[0]['start_date']=='2026-12-03' and obs[0]['deadline']=='2026-12-07'
    assert '보안 아키텍트' in obs[0]['list_role_hint']
    assert obs[0]['detail_url'] is None and obs[0]['application']=='unverified'
    assert static_list_observations({'url':u,'html':'<div hidden>'+h+'</div>','error':None},s)==[]
    assert static_list_observations({'url':u,'html':h,'error':'http_403'},s)==[]
    assert static_list_observations({'url':'https://www.samsungcareers.com/hr/?no=1','html':h,'error':None},s)==[]
    assert static_list_observations({'url':u,'html':h.replace('/my/','/hr/?no=12345'),'error':None},s)==[]

def test_static_shinhan_shared_href_preserves_employment_hint():
    from collector import static_list_observations
    s=S['shinhansec']; u=s['urls'][0]
    h='<ul><li><a href="#">원신한·제휴서비스부 경력직 채용 경력 계약직 ~2026.12.13 D-9</a></li><li><a href="#">AX본부 경력직 채용 경력 정규직 or 계약직 ~2027.01.03 D-30</a></li><li><a href="#">경력직 채용 입사지원서 작성 경력 계약직 ~2026.12.31 D-27</a></li></ul>'
    obs=static_list_observations({'url':u,'html':h,'error':None},s)
    assert len(obs)==2
    assert {o['employment_hint'] for o in obs}=={'nonpermanent_or_mixed'}
    assert all(o['detail_url'] is None and o['application']=='unverified' for o in obs)

def test_http_list_evidence_survives_failed_js_without_claiming_link(monkeypatch):
    from collector import Fetcher
    s=S['samsung'];u='https://www.samsungcareers.com/subsid/detail/E21'
    h='<a href="#">삼성화재 경력사원 채용(IT보안) 경력 2026. 12. 03 ~ 2026. 12. 07</a>'
    f=Fetcher(True)
    monkeypatch.setattr(f,'http',lambda url:{'url':u,'html':h,'error':None,'method':'http'})
    monkeypatch.setattr(f,'render',lambda *a:{'url':u,'html':'','error':'http_403','method':'js'})
    result,attempts=f.fetch(u,lambda r:False,s)
    assert len(result['list_observations'])==1 and 'js:http_403' in attempts


def test_detail_lanes_reserve_core_slots_against_broad_backlog():
    from collector import detail_lane_order
    broad=[job()|{'id':f'b{i}','title':f'경력사원 채용(IT, 디지털) {i}'} for i in range(20)]
    core=[job()|{'id':f'c{i}','title':f'백엔드 개발자 {i}'} for i in range(5)]
    old={'jobs':{j['id']:{'last_detail_attempt_at':'2026-12-03'} for j in core}}
    ordered=detail_lane_order(broad+core,old)
    assert len(ordered)==25 and len({j['id'] for j in ordered})==25
    assert ordered[0]['id'].startswith('c')
    assert ordered[1]['id'].startswith('b')
    assert sum(j['id'].startswith('c') for j in ordered[:6])==5

def test_detail_lanes_new_core_and_no_core_source():
    from collector import detail_lane_order,prioritize_jobs
    a=job()|{'id':'a','title':'서버 개발자'}
    b=job()|{'id':'b','title':'경력사원 채용(IT, 디지털)'}
    c=job()|{'id':'c','title':'백엔드 개발자'}
    d=job()|{'id':'d','title':'클라우드 엔지니어'}
    old={'jobs':{'c':{'last_detail_attempt_at':'2026-12-03'},'d':{'last_detail_attempt_at':'2026-12-03'}}}
    assert [j['id'] for j in detail_lane_order([c,b,a,d],old)]==['a','b','c','d']
    assert detail_lane_order([d,b],old)==prioritize_jobs([d,b],old)


def test_observed_core_queue_misclassifications_and_bounded_cap():
    from collector import candidate_priority,planned_detail_cap
    excluded=['Server Developer [산업기능요원/전문연구요원] 병역특례 ・ 개발 ・ Kotlin ・ Spring 토스','[2026 신입사원 수시채용] IT 개발/운영 부문']
    conditional=['검색 플랫폼 개발자 (Front-end) IT Front-end Engineering 경력 5년 이상 정규직 CJ올리브영','[SDV] Embedded SW Platform Developer - OS/Mode 모듈 개발 및 플랫폼 개발','Network Software Engineer golang ・ 백엔드 ・ 제로트러스트','ML Backend Engineer ML ・ Backend ・ Python']
    core=['Back-end Engineer (광고) IT Back-end Engineering 경력 4년 이상 정규직 CJ올리브영','Server Developer (Commerce)','서버 개발자 (Platform/Product)']
    assert all(candidate_priority({'title':t})==3 for t in excluded)
    assert all(candidate_priority({'title':t})==1 for t in conditional)
    assert all(candidate_priority({'title':t})==0 for t in core)
    jobs=[{'id':str(i),'title':'백엔드 개발자'} for i in range(9)]+[{'id':'b','title':'IT 경력사원 채용'}]
    assert planned_detail_cap({'core_detail_cap':10},jobs,6)==10
    assert planned_detail_cap({},jobs,6)==6
    assert planned_detail_cap({'core_detail_cap':10},jobs[:2],6)==2
    assert planned_detail_cap({'core_detail_cap':10},[{'title':'IT 경력사원 채용'}]*12,6)==6


def test_fetcher_stops_same_host_after_explicit_block(monkeypatch):
    from collector import Fetcher
    f=Fetcher(True)
    calls=[]
    def http(url):
        calls.append(url)
        return {'url':url,'html':'','error':'http_403','method':'http'}
    monkeypatch.setattr(f,'http',http)
    monkeypatch.setattr(f,'render',lambda *a: (_ for _ in ()).throw(AssertionError('blocked HTTP must not render')))
    a='https://example.org/jobs/1'
    b='https://example.org/jobs/2'
    c='https://another.example/jobs/1'
    assert f.fetch(a,lambda r:False)[0]['error']=='http_403'
    assert f.fetch(b,lambda r:False)==({'url':b,'html':'','method':'none','error':'restricted_origin_skipped'},[])
    assert f.fetch(c,lambda r:False)[0]['error']=='http_403'
    assert calls==[a,c]

def test_blocked_list_origin_does_not_consume_detail_attempt(monkeypatch):
    from collector import Fetcher,verify_jobs
    monkeypatch.setattr(Fetcher,'http',lambda *a: (_ for _ in ()).throw(AssertionError('must not request blocked origin')))
    assert verify_jobs({'id':'toss'},[{'url':'https://toss.im/career/job-detail?job_id=1'}],True,6,['toss.im'])==[]
