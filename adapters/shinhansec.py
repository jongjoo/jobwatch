"""Shinhan Securities header parser validated on historical controls. Historical/closed jobs are valid
negative controls; no visible button is treated as proof of an active application."""
import re
from collector import allowed, job_key, clean, parse_html, date_iso, stable_detail_hash
def norm(s):return re.sub(r'[^a-z0-9가-힣]','',clean(s).lower())
def shinhansec_shadow(result,job,source):
    out={'status':'identity_unproven','application':'unverified','employment':'unknown','experience_years':None,'experience_bound':None,'deadline':None}
    if source['id']!='shinhansec':return out|{'status':'not_supported'}
    if result.get('error') or not allowed(result.get('url',''),source):return out|{'status':'access_unverified'}
    if job_key(source['id'],result['url'])!=job['id']:return out|{'status':'identity_mismatch'}
    soup=parse_html(result['html'])
    for e in soup.select('script,style,template,noscript,[hidden],[aria-hidden="true"],[style*="display:none"],[style*="display: none"]'):e.decompose()
    headings=[h for h in soup.select('h1,h2,h3,h4') if norm(h.get_text(' ',strip=True))==norm(job['title'])]
    if len(headings)!=1:return out
    for p in headings[0].parents:
        if p.name in ('body','html','[document]'):break
        t=clean(p.get_text(' ',strip=True))
        if len(t)>30000:continue
        if not all(re.search(x,t) for x in (r'모집\s*구분',r'근무\s*형태',r'마감일',r'모집\s*분야',r'지원\s*자격')):continue
        header=re.split(r'모집\s*분야',t,maxsplit=1)[0]
        e=re.search(r'근무\s*형태\s*[:：]?\s*(.+?)(?=\s*모집\s*인원|\s*마감일|$)',header)
        d=re.search(r'마감일\s*[:：]?\s*(20\d{2}[./-]\s*\d{1,2}[./-]\s*\d{1,2})(?:\s+(\d{1,2}:\d{2}))?',header)
        req=re.split(r'지원\s*자격',t,maxsplit=1)[1]
        req=re.split(r'우대\s*사항|채용\s*절차|필수\s*체크\s*사항',req,maxsplit=1)[0]
        exp=re.search(r'경력\s*(\d+)\s*년\s*(이상|이하)',req)
        emp='unknown'
        if e and re.search(r'계약직|기간제|전환심사',e[1]):emp='nonpermanent_or_mixed'
        elif e and re.fullmatch(r'정규직',clean(e[1])):emp='permanent_text'
        return out|{'status':'matched_detail_review','employment':emp,'deadline':date_iso(d[1]) if d else None,'deadline_time':d[2] if d else None,
                    'experience_years':int(exp[1]) if exp else None,'experience_bound':('minimum' if exp[2]=='이상' else 'maximum') if exp else None,'section_hash':stable_detail_hash(t)}
    return out|{'status':'detail_scope_unproven'}
