from datetime import datetime
from zoneinfo import ZoneInfo
from schedule_gate import decide
from collector import listing_observation, public_card_candidate
import json
from pathlib import Path
K=ZoneInfo('Asia/Seoul')
def dt(h,m=0,d=4):return datetime(2026,12,d,h,m,tzinfo=K)
def data(mode='morning',day=4):
    return {'mode':mode,'slot_date':f'2026-12-{day:02d}','generated_at':dt(5,30,day).isoformat(),'started_at':dt(5,18,day).isoformat(),'run_id':'1','code_sha':'a','collection_status':'partial','list_sources_with_items':15}
def test_primary_backup_and_late_schedule():
    assert decide('schedule','17 20 * * *','manual',dt(5,17),{})['run']
    assert not decide('schedule','43 21 * * *','manual',dt(6,43),data())['run']
    assert decide('schedule','43 21 * * *','manual',dt(6,43),data(day=3))['run']
    assert decide('schedule','17 6 * * *','manual',dt(17,20),{})['mode']=='evening'
    assert not decide('schedule','17 20 * * *','manual',dt(17,20),{})['run']
def test_failed_or_wrong_slot_is_not_fresh():
    for bad in [data()|{'collection_status':'no_lists_collected'},data()|{'run_id':None},data()|{'mode':'manual'},data()|{'slot_date':'2026-12-03'},data()|{'started_at':dt(4).isoformat()}]:
        assert decide('schedule','43 21 * * *','manual',dt(6,43),bad)['run']
def test_manual_push_does_not_overwrite_slot():
    assert decide('push','','morning',dt(6),{})['mode']=='manual'
    assert decide('workflow_dispatch','','evening',dt(17),{})['mode']=='evening'
def test_shinhan_card_is_not_active_detail():
    cfg=json.loads((Path(__file__).resolve().parents[1]/'sources.json').read_text())
    s=next(x for x in cfg['sources'] if x['id']=='shinhansec')
    t='AX본부 경력직 채용';context=t+' 경력 계약직 ~2027.01.03 D-31'
    assert public_card_candidate(t,context,s)
    o=listing_observation(t,context,s['urls'][0],s)
    assert o['deadline']=='2027-01-03' and o['employment_hint']=='nonpermanent_or_mixed' and o['detail_url'] is None and o['application']=='unverified'
    assert listing_observation('입사지원서 작성',context,s['urls'][0],s) is None
    assert listing_observation(t,context+' 2027.02.01',s['urls'][0],s) is None
def test_lg_shadow_exact_title_and_scope():
    from diagnostics.lg_shadow import lg_shadow
    cfg=json.loads((Path(__file__).resolve().parents[1]/'sources.json').read_text())
    s=next(x for x in cfg['sources'] if x['id']=='lg')
    u='https://careers.lg.com/apply/detail?id=1002287'
    j={'id':'lg:1002287','title':'[비즈테크아이] QMS 구축 프로젝트 PM/PL 모집 (경력)'}
    h=f'<div><div>{j["title"]}</div><p>공고 요약</p><p>지원 마감 ~ 2026.12.31 23:59까지</p><p>채용 회사 비즈테크아이</p><p>주요 업무</p><p>프로젝트 업무</p><p>필수 사항</p><p>경력 : IT 시스템 구축 프로젝트 경력 10년 이상</p><p>우대 사항</p><p>고용형태 경력 정규직 또는 기간제</p></div>'
    m=lg_shadow({'html':h,'url':u,'error':None},j,s)
    assert m['status']=='matched_detail_review' and m['employment']=='nonpermanent_or_mixed' and m['experience_years']==10 and m['deadline']=='2026-12-31'
    assert lg_shadow({'html':h.replace('필수 사항','공통 메뉴'),'url':u,'error':None},j,s)['status']=='detail_scope_unproven'


def test_additional_recovery_crons_preserve_slot_and_skip_saved_report():
    for cron,h,mode in [('13 22 * * *',7,'morning'),('13 0 * * *',9,'morning'),('13 8 * * *',17,'evening'),('13 10 * * *',19,'evening')]:
        d=decide('schedule',cron,'manual',dt(h,13),{})
        assert d['run'] and d['mode']==mode and d['slot_date']=='2026-12-04'
        saved=data(mode)|{'started_at':dt(5,18).isoformat() if mode=='morning' else dt(15,18).isoformat(),'generated_at':dt(5,30).isoformat() if mode=='morning' else dt(15,30).isoformat()}
        assert not decide('schedule',cron,'manual',dt(h,13),saved)['run']
    assert not decide('schedule','13 0 * * *','manual',dt(17,20),{})['run']
    assert not decide('schedule','13 10 * * *','manual',dt(5,30,5),{})['run']


def test_late_wakeup_recovers_current_missing_slot():
    from schedule_gate import reconcile_schedule
    # Observed delayed 09:13 invocation at 16:45 should recover evening.
    evening=reconcile_schedule('schedule','13 0 * * *','manual',dt(16,45),{'morning':data()})
    assert evening['run'] and evening['mode']=='evening'
    assert evening['trigger']=='cross_slot_recovery' and evening['original_slot']=='morning'
    assert evening['slot_date']=='2026-12-04'
    # Earlier delay at 12:38 can still recover today's morning.
    morning=reconcile_schedule('schedule','13 22 * * *','manual',dt(12,38),{})
    assert morning['run'] and morning['mode']=='morning'
    assert not reconcile_schedule('schedule','13 22 * * *','manual',dt(12,38),{'morning':data()})['run']

def test_cross_slot_recovery_checks_current_report_not_old_report():
    from schedule_gate import reconcile_schedule
    saved=data('evening')|{'started_at':dt(15,18).isoformat(),'generated_at':dt(15,30).isoformat()}
    assert not reconcile_schedule('schedule','13 0 * * *','manual',dt(16,45),{'evening':saved})['run']
    assert reconcile_schedule('schedule','13 10 * * *','manual',dt(5,30,5),{'evening':saved})['mode']=='morning'
    assert not reconcile_schedule('schedule','13 10 * * *','manual',dt(2,30,5),{})['run']
    assert not reconcile_schedule('schedule','unknown','manual',dt(17),{})['run']
    assert reconcile_schedule('workflow_dispatch','','manual',dt(17),{})['mode']=='manual'


def test_deployment_recovery_does_not_promote_manual_or_overwrite_valid_slot():
    from schedule_gate import reconcile_schedule
    manual=data('manual')|{'started_at':dt(20,25).isoformat(),'generated_at':dt(20,30).isoformat()}
    d=reconcile_schedule('push','','manual',dt(22,43),{'evening':manual})
    assert d['run'] and d['mode']=='evening' and d['trigger']=='deployment_recovery'
    assert d['slot_date']=='2026-12-04'
    saved=data('evening')|{'started_at':dt(15,18).isoformat(),'generated_at':dt(15,30).isoformat()}
    d=reconcile_schedule('push','','manual',dt(22,43),{'evening':saved})
    assert d['run'] and d['mode']=='manual' and d['slot_date']==''
    assert reconcile_schedule('push','','manual',dt(2),{})['mode']=='manual'
    assert reconcile_schedule('workflow_dispatch','','manual',dt(22,43),{})['mode']=='manual'
    assert reconcile_schedule('push','','manual',dt(6),{})['mode']=='morning'
