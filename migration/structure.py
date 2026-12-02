"""Read-only structure probe for remaining failed sources; no production writes.

Only normal public GET/render is used. Report categorical layout evidence, not HTML,
raw text, credential-bearing URLs or job/application actions.
"""
import argparse,json,re,sys
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from collections import Counter
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from collector import Fetcher,allowed,job_key,extract_result,parse_html,clean,iso,diagnostic_counts
from urllib.parse import urljoin
LABELS={
 'duties':r'주요\s*업무|담당\s*업무|직무\s*소개|모집\s*분야|수행\s*업무|업무\s*내용|responsibilities|job\s*overview|합류하면\s*함께\s*할\s*업무',
 'required':r'지원\s*자격|자격\s*요건|필수\s*역량|필수\s*조건|이런\s*분과\s*함께하고\s*싶어요|requirements|qualifications',
 'preferred':r'우대\s*(?:사항|조건)|preferred',
 'employment':r'고용\s*형태|근무\s*형태|직원\s*유형|근로\s*조건|employment\s*type',
 'deadline':r'마감일|모집\s*기간|접수\s*기간|영입\s*마감일',
 'location':r'근무\s*(?:지|지역|장소)|location',
}
def read(p):return json.loads((ROOT/p).read_text(encoding='utf-8'))
def structural_evidence(result,source,expected_title=None):
    if result.get('error') or not allowed(result.get('url',''),source):
        return {'status':'access_unverified','error':result.get('error') or 'outside_source'}
    soup=parse_html(result['html'])
    for x in soup.select('script,style,template,noscript,[hidden],[aria-hidden="true"],[style*="display:none"],[style*="display: none"]'):x.decompose()
    norm=lambda x:re.sub(r'[^a-z0-9가-힣]','',clean(x).lower())
    target=norm(expected_title or '')
    heading_tags=Counter(h.name for h in soup.select('h1,h2,h3,h4,h5,h6'))
    labels={key:{} for key in LABELS}
    title_tags=Counter()
    # Exact short text in a semantic element or leaf; count categories only.
    for el in soup.select('h1,h2,h3,h4,h5,h6,dt,th,strong,b,p,div,span,label'):
        if el.name in ('p','div','span') and el.find(recursive=False):continue
        t=clean(el.get_text(' ',strip=True))
        if not t or len(t)>200:continue
        if target and norm(t)==target:title_tags[el.name]+=1
        for key,pattern in LABELS.items():
            if re.fullmatch(pattern,t,flags=re.I):
                labels[key][el.name]=labels[key].get(el.name,0)+1
    body_text=clean(soup.get_text(' ',strip=True))
    return {'status':'structure_observed_not_verified','heading_tags':dict(heading_tags),
            'exact_expected_title_tags':dict(title_tags),
            'section_label_tags':{k:v for k,v in labels.items() if v},
            'body_text_length':len(body_text),'semantic_regions':len(soup.select('main,article,[role="main"]')),
            'dialog_count':len(soup.select('[role="dialog"],[aria-modal="true"]')),
            'known_detail_link_count':len(extract_result(result,source)),
            'diagnostics':diagnostic_counts(result['html'],result['url'],source)}
def probe(source,plan):
    f=Fetcher(True)
    out={'id':source['id'],'family':plan['family'],'production_stage':plan['stage'],'probes':[]}
    try:
        targets=[{'url':plan['list_url'],'kind':'official_list'}]+plan['detail_leads']
        for lead in targets:
            if not allowed(lead['url'],source):out['probes'].append({'kind':lead['kind'],'status':'outside_source'});continue
            if lead['kind']=='official_list':
                accept=lambda r:bool(extract_result(r,source))
            else:
                # If HTTP does not show distinct detail structure, use normal JS fallback.
                def accept(r):
                    e=structural_evidence(r,source,lead.get('title'))
                    return bool(e.get('section_label_tags',{}).get('duties') and e.get('section_label_tags',{}).get('required'))
            try:
                result,attempts=f.fetch(lead['url'],accept,source)
                e=structural_evidence(result,source,lead.get('title'))
                e.update(kind=lead['kind'],url=lead['url'],attempts=attempts,
                         same_id=allowed(result.get('url',''),source) and job_key(source['id'],result['url'])==job_key(source['id'],lead['url']) if lead['kind']!='official_list' else None)
                out['probes'].append(e)
            except Exception as e:out['probes'].append({'kind':lead['kind'],'url':lead['url'],'status':'worker_failed','error_type':type(e).__name__})
    finally:f.close()
    return out
def main():
    ap=argparse.ArgumentParser();ap.add_argument('--output',default='migration-output');ap.add_argument('--workers',type=int,default=3)
    args=ap.parse_args();cfg={x['id']:x for x in read('sources.json')['sources']};reg=read('migration/registry.json')
    rows=[r for r in reg['sources'] if r['live_probe']]
    with ThreadPoolExecutor(max_workers=args.workers) as ex:results=list(ex.map(lambda p:probe(cfg[p['id']],p),rows))
    out=Path(args.output);out.mkdir(parents=True,exist_ok=True)
    summary={'generated_at':iso(),'registered_sources':len(reg['sources']),'probed_sources':len(rows),'overall_recall':None,'results':results}
    (out/'structure.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    lines=['# Remaining source structural evidence',f"{len(rows)} targeted sources; no claim of open jobs or full coverage."]
    for r in results:
        lines.append(f"## {r['id']}")
        for p in r['probes']:
            lines.append(f"- {p['kind']}: {p['status']}; error={p.get('error')}; headings={p.get('heading_tags')}; exact-title={p.get('exact_expected_title_tags')}; section-labels={p.get('section_label_tags')}; links={p.get('known_detail_link_count')}")
    (out/'structure.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    print('\n'.join(lines))
if __name__=='__main__':main()
