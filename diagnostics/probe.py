"""Read-only per-site diagnostic runner. Never mutates production data.
Live observations are not independent ground truth; historical examples can expire.
No paid endpoints, login, application clicks, bypasses or response-body persistence.
"""
import argparse, json, sys, time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from collector import (Fetcher,allowed,collect_source,generic_detail_metadata as detail_metadata,job_key,iso,
                       extract_result,diagnostic_counts,public_url)

from diagnostics.shadow import candidate_shadow,reference_metrics

def read(path):
    return json.loads(path.read_text(encoding='utf-8'))

def check_profiles(cfg,profiles,baseline):
    ids=[s['id'] for s in cfg['sources']]
    assert len(ids)==len(set(ids)), 'duplicate source id'
    assert sorted(ids)==sorted(p['id'] for p in profiles['profiles']), 'profile coverage mismatch'
    assert sorted(ids)==sorted(p['id'] for p in baseline['sources']), 'baseline coverage mismatch'
    by_id={s['id']:s for s in cfg['sources']}
    for p in profiles['profiles']:
        assert p['family'] and p['plan'] and p['priority'] in ('P0','P1','P2')
        for url in p['additional_urls']:assert allowed(url,by_id[p['id']]), 'additional route not public same-origin'
    for b in baseline['sources']:
        s=by_id[b['id']]
        for j in b['detail_sample']:
            assert allowed(j['url'],s), 'historical sample outside source'
            assert job_key(s['id'],j['url'])==j['id'], 'historical ID migration must be explicit'
    return len(ids)

def detail_probe(f,job,s):
    """Run the unchanged production parser on a known historical sample, inspect
    evidence categories separately; never label a page open or closed."""
    started=time.monotonic()
    def accept(r):return detail_metadata(r,job,s)['detail_status']=='matched_detail_review' or (candidate_shadow(r,job,s) or {}).get('status')=='matched_detail_review'
    result,attempts=f.fetch(job['url'],accept,s)
    m=detail_metadata(result,job,s)
    final=result.get('url','')
    safe=allowed(final,s)
    return {'id':job['id'],'title':job['title'],'url':job['url'],
            'baseline_status':job['observed_status'],'status':m['detail_status'],
            'same_id':safe and job_key(s['id'],final)==job['id'],
            'final_url':final if safe else None,'attempts':attempts,
            'employment':m.get('employment'),'geography':m.get('geography'),
            'deadline':m.get('deadline'),'application':m.get('application'),
            'diagnostics':diagnostic_counts(result['html'],final,s) if safe and not result.get('error') else {},
            'shadow':candidate_shadow(result,job,s),
            'seconds':round(time.monotonic()-started,2)}

def extra_probe(f,url,s):
    start=time.monotonic()
    def accept(r):return allowed(r['url'],s) and bool(extract_result(r,s))
    r,attempts=f.fetch(url,accept,s)
    safe=allowed(r['url'],s)
    links=extract_result(r,s) if safe and not r.get('error') else []
    return {'url':url,'attempts':attempts,'identified':len(links),
            'observations':len(r.get('list_observations',[])),
            'error':r.get('error'),'diagnostics':diagnostic_counts(r['html'],r['url'],s) if safe and not r.get('error') else {},
            'seconds':round(time.monotonic()-start,2)}

def probe(s,profile,b,live,reference=None):
    result={'id':s['id'],'family':profile['family'],'priority':profile['priority'],
            'baseline_links':b['links'],'baseline_detail_counts':b['detail_counts'],
            'plan':profile['plan'],'live_status':'not_run'}
    if not live:return result
    started=time.monotonic()
    jobs=[]
    try:
        jobs,audit=collect_source(s,True)
        result.update(live_status='partial_list' if jobs else 'no_individual_links',
                      observed_links=len(jobs),list_status=audit.get('status'),
                      list_errors=sorted(set(x['error'] for x in audit.get('attempts',[]) if x.get('error'))),
                      list_only_count=sum(len(x.get('list_observations',[])) for x in audit.get('attempts',[])),
                      pagination_exhaustive=audit.get('pagination_exhaustive',False),
                      unique_pages=audit.get('unique_pages'),repeated_pages=audit.get('repeated_pages'))
    except Exception as e:
        result.update(live_status='worker_failed',error_type=type(e).__name__)
    if reference:
        expected=[job_key(s['id'],j['url']) for j in reference['cases'] if not j.get('kind','').startswith('historical')]
        result['indexed_sample']=reference_metrics(expected,[j['id'] for j in jobs])
    f=Fetcher(True)
    try:
        result['alternative_routes']=[]
        for url in profile['additional_urls']:
            try:result['alternative_routes'].append(extra_probe(f,url,s))
            except Exception as e:result['alternative_routes'].append({'url':url,'error_type':type(e).__name__})
        result['detail_tests']=[]
        for j in b['detail_sample']:
            try:result['detail_tests'].append(detail_probe(f,j,s))
            except Exception as e:result['detail_tests'].append({'id':j['id'],'url':j['url'],'status':'worker_failed','error_type':type(e).__name__})
        if reference:
            result['reference_detail_tests']=[]
            for case in reference['cases']:
                j=case|{'id':job_key(s['id'],case['url']),'observed_status':'independent_index_sample'}
                try:
                    d=detail_probe(f,j,s)
                    d['expected_employment']=case.get('employment')
                    d['expected_years']=case.get('years')
                    d['expected_bound']=case.get('experience_bound')
                    d['expected_deadline']=case.get('deadline')
                    d['reference_kind']=case.get('kind','indexed_detail')
                    observed=d.get('shadow') or {'status':d['status'],'employment':d.get('employment'),'deadline':d.get('deadline')}
                    fields={'employment':'employment','years':'experience_years','experience_bound':'experience_bound','deadline':'deadline'}
                    d['field_checks']={k:observed.get(v)==case[k] for k,v in fields.items() if case.get(k) is not None}
                    d['reference_result']='matched' if observed.get('status')=='matched_detail_review' and all(d['field_checks'].values()) else 'not_matched'
                    result['reference_detail_tests'].append(d)
                except Exception as e:result['reference_detail_tests'].append({'id':j['id'],'status':'worker_failed','error_type':type(e).__name__})
    finally:f.close()
    result['seconds']=round(time.monotonic()-started,2)
    return result

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--live',action='store_true')
    ap.add_argument('--workers',type=int,default=4)
    ap.add_argument('--source',action='append')
    ap.add_argument('--output',default='diagnostic-output')
    args=ap.parse_args()
    cfg=read(ROOT/'sources.json');profiles=read(ROOT/'diagnostics/site_profiles.json');baseline=read(ROOT/'diagnostics/baseline.json')
    n=check_profiles(cfg,profiles,baseline)
    sources=[s for s in cfg['sources'] if not args.source or s['id'] in args.source]
    if args.source and set(args.source)!={s['id'] for s in sources}:raise SystemExit('unknown source')
    pp={x['id']:x for x in profiles['profiles']};bb={x['id']:x for x in baseline['sources']}
    refs={x['id']:x for x in read(ROOT/'diagnostics/reference_cases.json')['sources']}
    # Separate recent production failures from independent reference cases.
    fresh=read(ROOT/'diagnostics/production_samples.json')
    sm={s['id']:s for s in cfg['sources']}
    for batch in fresh['sources']:
        sid=batch['id']; known={j['id'] for j in bb[sid]['detail_sample']}
        for j in batch['cases']:
            assert allowed(j['url'],sm[sid]) and job_key(sid,j['url'])==j['id']
            if j['id'] not in known:bb[sid]['detail_sample'].append(j);known.add(j['id'])
    out=Path(args.output);out.mkdir(parents=True,exist_ok=True)
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        results=list(pool.map(lambda s:probe(s,pp[s['id']],bb[s['id']],args.live,refs.get(s['id'])),sources))
    summary={'generated_at':iso(),'detail_sample_sources':sum(bool(r.get('detail_tests') or r.get('reference_detail_tests')) for r in results),'sources_without_detail_sample':[r['id'] for r in results if not r.get('detail_tests') and not r.get('reference_detail_tests')],'reference_outcomes':dict(Counter(d.get('reference_result','not_evaluated') for r in results for d in r.get('reference_detail_tests',[]))),'configured_sources':n,'selected_sources':len(sources),
             'live':args.live,'baseline_run':baseline['run_id'],
             'status_counts':dict(Counter(x['live_status'] for x in results)),
             'detail_status_counts':dict(Counter(x['status'] for r in results for x in r.get('detail_tests',[]))),
             'independent_recall':None,'results':results}
    (out/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    rows=['# Site diagnostic report','',f"Configured: {n}; selected: {len(sources)}; live: {args.live}",'Historical samples are not active-job truth; no recall claim.','', '| Source | Family | Baseline links | New links | Detail tests | Status |','|---|---|---:|---:|---|---|']
    for r in results:
        ds=Counter(x['status'] for x in r.get('detail_tests',[]))
        rows.append(f"| {r['id']} | {r['family']} | {r['baseline_links']} | {r.get('observed_links','—')} | {dict(ds)} | {r['live_status']} |")
    rows+=['',f"Detail sample sources: {summary['detail_sample_sources']}/{len(sources)}; missing: {summary['sources_without_detail_sample']}",f"Reference outcomes: {summary['reference_outcomes']}",'','## Alternative routes and structural evidence']
    for r in results:
        for alt in r.get('alternative_routes',[]):
            rows.append(f"- {r['id']} {alt.get('url')}: links={alt.get('identified')}, observations={alt.get('observations')}, error={alt.get('error') or alt.get('error_type')}")
        if r.get('indexed_sample'):
            rows.append(f"- {r['id']} indexed sample: {r['indexed_sample']}")
        for d in r.get('reference_detail_tests',[]):
            rows.append(f"- Reference {d['id']} old={d['status']} shadow={d.get('shadow')}, expected={d.get('expected_employment')}/{d.get('expected_years')}/{d.get('expected_bound')}/{d.get('expected_deadline')}, field_checks={d.get('field_checks')}, result={d.get('reference_result')}")
        for d in r.get('detail_tests',[]):
            if d.get('shadow'):rows.append(f"- Historical {d['id']} old={d['status']} shadow={d['shadow']}")
    (out/'summary.md').write_text('\n'.join(rows)+'\n',encoding='utf-8')
    print('\n'.join(rows))
if __name__=='__main__':main()
