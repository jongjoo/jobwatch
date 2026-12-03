"""Greeting-style experimental parser. Exact title/URL and bounded explicit
section evidence; list-card metadata is not detail or application proof."""
import re
from collector import allowed,job_key,clean,parse_html,date_iso,stable_detail_hash

def norm(s):return re.sub(r'[^a-z0-9가-힣]','',clean(s).lower())

def title_only(title,sid):
    t=clean(title)
    # Only strip exact observed card metadata, anchored to an employment/experience tail.
    if sid=='oliveyoung':
        m=re.fullmatch(r'(.+?)\s+IT\s+(?:Back-end|Front-end|Full-stack)\s+Engineering\s+경력\s+\d+(?:\s*~\s*\d+)?\s*년(?:\s*(?:이상|이하))?\s+(?:정규직|계약직)\s+CJ올리브영',t,re.I)
        if m:return clean(m[1])
    if sid=='autoever':
        m=re.fullmatch(r'(.+?)\s+(?:SDx\(스마트제조\)|SDV\(차량전장SW\)|Enterprise IT)(?:\s+.{1,100}?)?\s+경력\s+\d+(?:\s*~\s*\d+)?\s*년(?:\s*(?:이상|이하))?\s+(?:정규직|계약직)\s+서울/경기\s+20\d{2}\.\s*\d{1,2}\.\s*\d{1,2},\s*\d{1,2}:\d{2}까지\s+D\s*-\s*\d+',t,re.I)
        if m:return clean(m[1])
    return t

DUTY=r'(?:주요\s*업무|담당\s*업무|업무\s*내용|직무\s*소개|수행\s*업무|합류하면\s*함께\s*할\s*업무|이런\s*일을\s*해요|이런\s*업무를\s*수행해요|Responsibilities)'
REQ=r'(?:지원\s*자격|자격\s*요건|필수\s*요건|필수\s*조건|필요\s*역량|이런\s*분과\s*함께하고\s*싶어요|이런\s*분을\s*찾아요|Qualifications|Requirements)'
PREF=r'(?:우대\s*사항|우대\s*조건|Preferred Qualifications|이런\s*분이라면\s*더욱\s*환영해요)'
STOP=r'(?:채용\s*절차|전형\s*절차|지원\s*방법|기타\s*사항|유의\s*사항)'

def greeting_shadow(r,j,s):
    out={'status':'identity_unproven','application':'unverified','employment':'unknown','experience_years':None,'experience_bound':None,'deadline':None}
    if s['id'] not in ('autoever','oliveyoung','mobility'):return out|{'status':'not_supported'}
    if r.get('error') or not allowed(r.get('url',''),s):return out|{'status':'access_unverified'}
    if job_key(s['id'],r['url'])!=j['id']:return out|{'status':'identity_mismatch'}
    soup=parse_html(r['html'])
    for el in soup.select('script,style,template,noscript,[hidden],[aria-hidden="true"],[style*="display:none"],[style*="display: none"]'):el.decompose()
    target=norm(title_only(j['title'],s['id']))
    nodes=[el for el in soup.select('h1,h2,h3,h4,h5,div,p,span,strong') if not el.find(recursive=False) and norm(el.get_text(' ',strip=True))==target]
    if len(nodes)!=1:return out|{'exact_title_count':len(nodes)}
    for scope in nodes[0].parents:
        if scope.name in ('body','html','[document]'):break
        body=clean(scope.get_text(' ',strip=True))
        if not 80<=len(body)<=30000:continue
        labels=[clean(el.get_text(' ',strip=True)) for el in scope.select('h1,h2,h3,h4,h5,h6,p,span,strong,b,dt,div') if not el.find(recursive=False)]
        ds=[x for x in labels if re.fullmatch(DUTY,x,re.I)]
        rs=[x for x in labels if re.fullmatch(REQ,x,re.I)]
        if len(ds)!=1 or len(rs)!=1:continue
        # The labels must bound two nonempty sections in the same scope.
        d=body.find(ds[0]);q=body.find(rs[0])
        if not 0<=d<q:continue
        duty=clean(body[d+len(ds[0]):q])
        req=clean(re.split(PREF+'|'+STOP,body[q+len(rs[0]):],maxsplit=1,flags=re.I)[0])
        if len(duty)<20 or len(req)<20:continue
        header=body[:d]
        emp='unknown'
        if re.search(r'계약직|기간제|정규직\s*전환|인턴',header):emp='nonpermanent_or_mixed'
        elif re.search(r'정규직',header):emp='permanent_text'
        exp=re.search(r'경력\s*(?:만\s*)?(\d+)\s*년\s*(이상|이하)',req)
        deadline=re.search(r'(?:마감일|마감\s*일시|접수\s*마감)\s*[:：]?\s*(20\d{2}[./-]\s*\d{1,2}[./-]\s*\d{1,2})',header)
        return out|{'status':'matched_detail_review','employment':emp,'deadline':date_iso(deadline[1]) if deadline else None,
                    'experience_years':int(exp[1]) if exp else None,'experience_bound':('minimum' if exp[2]=='이상' else 'maximum') if exp else None,
                    'section_hash':stable_detail_hash(duty+' '+req),'exact_title_count':1}
    return out|{'status':'detail_scope_unproven','exact_title_count':1}
