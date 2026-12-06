"""Collection reliability policy. Historical counts are observations, not ground truth.

Retries are bounded, never attempted after a block/limit, and never promote
historical links to current observations. Counts are per source and per route.
"""
from datetime import datetime,timedelta
from statistics import median
import json
from urllib.parse import urlsplit

BLOCKS=('http_401','http_403','http_429','challenge_or_block')
MIN_BASE=5
DROP_RATIO=.5
def access_restricted(error):
    return any(b in str(error or '').lower() for b in BLOCKS)

def blocked_origins(audit):
    """Explicit blocks only, not timeouts or ordinary no-link observations."""
    hosts=set(audit.get('restricted_hosts',[]))
    attempts=list(audit.get('attempts',[]))
    retry=(audit.get('health') or {}).get('retry') or {}
    attempts+=retry.get('attempts',[])
    for a in attempts:
        if any(access_restricted(e) for e in [a.get('error'),*a.get('attempts',[])]):
            for u in (a.get('url'),a.get('final_url')):
                if u:hosts.add(urlsplit(u).netloc.lower())
    return sorted(hosts)

def restricted(audit):
    return bool(blocked_origins(audit) or access_restricted(audit.get('error')) or
                any(access_restricted(e) for a in audit.get('attempts',[]) for e in [a.get('error'),*a.get('attempts',[])]))

def baseline_counts(outdir,stamp,max_files=12):
    """Use recent retained observations; ignore expired/invalid/future snapshots.
    Keep upper-half median so one partial run cannot reset the baseline."""
    now=datetime.fromisoformat(stamp)
    cutoff=now-timedelta(days=7)
    samples={}
    route_samples={}
    for path in sorted((outdir/'history').glob('*/*.json'),reverse=True)[:max_files]:
        try:
            r=json.loads(path.read_text(encoding='utf-8'))
            t=datetime.fromisoformat(r['generated_at'])
            if not cutoff<=t<=now:continue
            for a in r.get('audits',[]):
                sid=a['source']
                if restricted(a):continue
                n=a.get('identified',0)
                if isinstance(n,int) and n>=0:samples.setdefault(sid,[]).append(n)
                for attempt in a.get('attempts',[]):
                    n=attempt.get('items',0)
                    if isinstance(n,int) and n>=0 and attempt.get('url'):
                        route_samples.setdefault(sid,{}).setdefault(attempt['url'],[]).append(n)
        except (OSError,ValueError,TypeError,KeyError,AttributeError):continue
    def reference(values):
        v=sorted(values,reverse=True)
        return int(median(v[:max(1,(len(v)+1)//2)]))
    return {sid:{'count':reference(v),'samples':len(v),
                 'routes':{url:reference(nums) for url,nums in route_samples.get(sid,{}).items()}}
            for sid,v in samples.items()}

def assess(audit,baseline):
    n=audit.get('identified',0); b=baseline.get('count') if baseline else None
    drops=[]
    routes=baseline.get('routes',{}) if baseline else {}
    for a in audit.get('attempts',[]):
        expected=routes.get(a.get('url'),0)
        got=a.get('items',0)
        if expected>=MIN_BASE and got<expected*DROP_RATIO:
            drops.append({'url':a['url'],'baseline':expected,'observed':got})
    # A known previously successful route never attempted is also a visibility gap.
    visited={a.get('url') for a in audit.get('attempts',[])}
    missing=[url for url,n in routes.items() if n>=MIN_BASE and url not in visited]
    ratio=round(n/b,4) if b else None
    severe=b is not None and b>=MIN_BASE and n<b*DROP_RATIO
    blocked=restricted(audit)
    if blocked:status='restricted'
    elif severe or drops:status='degraded'
    elif not n:status='no_links'
    elif missing:status='partial_missing_routes'
    else:status='observed_partial'
    return {'status':status,'baseline_count':b,'baseline_samples':baseline.get('samples',0) if baseline else 0,
            'observed_count':n,'count_ratio':ratio,'route_drops':drops,'missing_routes':missing,
            'retry_allowed':not blocked and bool(severe or drops) and not audit.get('error')}

def collect_reliable(source,browser,baseline,collect_fn):
    records,audit=collect_fn(source,browser)
    initial=assess(audit,baseline)
    retry=None
    # Only retry one degraded source, normal public navigation, no block retries.
    # A source-wide rerun is limited to the original configured list paths.
    if browser and initial['retry_allowed']:
        try:
            new,second=collect_fn(source,browser)
            if not restricted(second):
                merged={j['id']:j for j in records}
                for j in new:merged.setdefault(j['id'],j)
                records=list(merged.values())
                retry={'status':'completed','identified':second.get('identified',0),'attempts':second.get('attempts',[])}
                # Keep the best per-route count for diagnosis, and all original attempts separately.
                best={a.get('url'):a for a in audit.get('attempts',[])}
                for a in second.get('attempts',[]):
                    if a.get('items',0)>best.get(a.get('url'),{}).get('items',-1):best[a.get('url')]=a
                audit=dict(audit,attempts=list(best.values()),identified=len(records),
                           related=sum(bool(j.get('related')) for j in records),
                           status='partial_list' if records else 'not_collected',
                           pagination_exhaustive=False)
            else:
                retry={'status':'restricted_stop','identified':second.get('identified',0),'attempts':second.get('attempts',[])}
        except Exception as e:retry={'status':'worker_failed','error_type':type(e).__name__}
    final=assess(audit,baseline)
    if retry and retry['status']=='restricted_stop':
        final['status']='restricted';final['retry_allowed']=False
    audit['health']=final|{'initial':initial,'retry':retry}
    return records,audit

def health_summary(audits):
    result={}
    for a in audits:
        h=a.get('health',{})
        state=h.get('status','unknown')
        result[state]=result.get(state,0)+1
    return result
