"""LG detail parser validated on BizTechI samples; exact unique title plus bounded role-specific scope."""
import re
from collector import allowed,job_key,clean,parse_html,date_iso,stable_detail_hash
def norm(s):return re.sub(r'[^a-z0-9가-힣]','',clean(s).lower())
def lg_shadow(r,j,s):
    out={'status':'identity_unproven','application':'unverified','employment':'unknown','deadline':None,'experience_years':None,'experience_bound':None}
    if r.get('error') or not allowed(r.get('url',''),s):return out|{'status':'access_unverified'}
    if job_key(s['id'],r['url'])!=j['id']:return out|{'status':'identity_mismatch'}
    soup=parse_html(r['html'])
    for el in soup.select('script,style,template,noscript,[hidden],[aria-hidden="true"],[style*="display:none"],[style*="display: none"]'):el.decompose()
    title=re.sub(r'\s+(?:D\s*-\s*\d+|상시)\s+(?:경력|신입|신입/경력)\s*$','',j['title'],flags=re.I)
    nodes=[el for el in soup.select('h1,h2,h3,h4,div,p,span') if not el.find(recursive=False) and norm(el.get_text(' ',strip=True))==norm(title)]
    if len(nodes)!=1:return out
    for scope in nodes[0].parents:
        if scope.name in ('body','html','[document]'):break
        body=clean(scope.get_text(' ',strip=True))
        if len(body)>35000:continue
        labels=[clean(el.get_text(' ',strip=True)) for el in scope.select('p,h1,h2,h3,h4,h5,div,span,strong') if not el.find(recursive=False)]
        if not all(x in labels for x in ('공고 요약','주요 업무','필수 사항')):continue
        # Summary fields before duties; require explicit dates and company.
        summary=body.split('주요 업무',1)[0]
        d=re.search(r'지원\s*마감\s*~?\s*(20\d{2}[./-]\s*\d{1,2}[./-]\s*\d{1,2})',summary)
        if not d or '채용 회사' not in summary:continue
        req=body.split('필수 사항',1)[1].split('우대 사항',1)[0].split('전형 절차',1)[0]
        exp=re.search(r'경력\s*[:：]?\s*[^.]{0,100}?(\d+)\s*년\s*(이상|이하)',req)
        e=re.search(r'고용형태.{0,260}',body)
        emp='unknown'
        if e and re.search(r'기간제|계약직|인턴|정규직\s*전환',e[0]):emp='nonpermanent_or_mixed'
        elif e and '정규직' in e[0]:emp='permanent_text'
        return out|{'status':'matched_detail_review','deadline':date_iso(d[1]),'employment':emp,'experience_years':int(exp[1]) if exp else None,'experience_bound':('minimum' if exp[2]=='이상' else 'maximum') if exp else None,'section_hash':stable_detail_hash(body)}
    return out|{'status':'detail_scope_unproven'}
