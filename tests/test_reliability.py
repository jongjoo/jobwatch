import json
from reliability import assess,collect_reliable,baseline_counts,health_summary

S={'id':'toss','urls':['https://example.org/jobs']}
U=S['urls'][0]
def audit(n,error=None):
    return {'source':'toss','identified':n,'related':n,'attempts':[{'url':U,'items':n,'error':error,'attempts':[]}],'status':'partial_list' if n else 'not_collected'}
def jobs(n):return [{'id':str(i),'related':True} for i in range(n)]
B={'count':291,'samples':4,'routes':{U:274}}
def test_toss_drop_is_detected_even_when_some_links_exist():
    h=assess(audit(10),B)
    assert h['status']=='degraded' and h['retry_allowed'] and h['route_drops']
def test_single_bounded_retry_recovers_only_observed_ids():
    calls=[]
    def collect(s,b):
        calls.append(1)
        n=10 if len(calls)==1 else 274
        return jobs(n),audit(n)
    rows,a=collect_reliable(S,True,B,collect)
    assert len(calls)==2 and len(rows)==274 and a['identified']==274
    assert a['health']['initial']['status']=='degraded' and a['health']['status']=='observed_partial'
def test_block_stops_retry_and_does_not_claim_success():
    calls=[]
    def collect(s,b):
        calls.append(1)
        return [],audit(0,'http_429')
    rows,a=collect_reliable(S,True,B,collect)
    assert len(calls)==1 and not rows and a['health']['status']=='restricted'
def test_retry_block_is_reported_and_first_observations_kept():
    calls=[]
    def collect(s,b):
        calls.append(1)
        return (jobs(10),audit(10)) if len(calls)==1 else ([],audit(0,'http_403'))
    rows,a=collect_reliable(S,True,B,collect)
    assert len(calls)==2 and len(rows)==10 and a['health']['status']=='restricted'
def test_failed_retry_stays_degraded_no_historical_injection():
    rows,a=collect_reliable(S,True,B,lambda s,b:(jobs(10),audit(10)))
    assert len(rows)==10 and a['health']['status']=='degraded'
def test_small_or_missing_baseline_is_not_proof_of_empty():
    assert assess(audit(0),{})['status']=='no_links'
    assert not assess(audit(0),{'count':1})['retry_allowed']
def test_missing_route_is_not_success():
    a=audit(291);a['attempts']=[]
    assert assess(a,B)['status']=='partial_missing_routes'
def test_reference_survives_one_bad_run(tmp_path):
    p=tmp_path/'history'/'2026-12-02';p.mkdir(parents=True)
    for i,n in enumerate([280,291,294,10]):
        (p/f'{i}.json').write_text(json.dumps({'generated_at':f'2026-12-02T1{i}:00:00+09:00','audits':[audit(n)]}))
    (p/'future.json').write_text(json.dumps({'generated_at':'2026-12-03T12:00:00+09:00','audits':[audit(999)]}))
    b=baseline_counts(tmp_path,'2026-12-02T20:00:00+09:00')
    assert b['toss']['count']==292 and b['toss']['samples']==4
def test_health_counts_not_full_recall():
    assert health_summary([{'health':{'status':'degraded'}},{'health':{'status':'observed_partial'}}])=={'degraded':1,'observed_partial':1}


def test_blocked_origins_keep_retry_evidence_and_ignore_timeouts():
    from reliability import blocked_origins
    a={'attempts':[{'url':'https://example.org/jobs','error':'ConnectTimeout','attempts':[]}],
       'health':{'retry':{'attempts':[{'url':'https://second.example/jobs','final_url':'https://third.example/jobs','error':'http_429','attempts':[]}]}}}
    assert blocked_origins(a)==['second.example','third.example']
    assert blocked_origins({'attempts':[{'url':'https://example.org/jobs','error':'Page.goto: Timeout 20000ms exceeded.','attempts':[]}]})==[]
