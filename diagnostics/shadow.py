"""Experimental site-specific parsers. No production writes or open-application assertions."""
import re
from collector import allowed,job_key,clean,parse_html,detail_metadata,stable_detail_hash

DUTIES='다음업무를통해목표를달성해요'
REQUIRED='이런분과함께하고싶어요'
PREFERRED='이런분이라면더욱환영해요'

def normalized(s):
    return re.sub(r'[^a-z0-9가-힣]','',clean(s).lower())

def style_title(s):
    # Only remove known trailing card metadata, never the role's parenthetical name.
    return clean(re.split(r'\s+채용\s*시\s*마감|\s+Tech\s+Backend(?:\s|$)',clean(s),maxsplit=1)[0])

def bounded_section(h,limit=18000):
    """Collect following siblings up to next section; reject nested headings and whole-page fallback."""
    parts=[]
    for el in h.next_siblings:
        if not getattr(el,'name',None):continue
        if el.name in ('h1','h2','h3','h4') or el.select_one('h1,h2,h3,h4'):break
        parts.append(clean(el.get_text(' ',strip=True)))
    text=clean(' '.join(parts))
    return text if 15<=len(text)<=limit else ''

def style_shadow(r,j,s):
    old=detail_metadata(r,j,s)
    out={'status':'not_matched','application':'unverified','identity':False,'scope':False}
    if s['id']!='kakaostyle':return out|{'status':'not_supported'}
    if r.get('error') or not allowed(r.get('url',''),s):return out|{'status':'access_unverified'}
    if job_key(s['id'],r['url'])!=j['id']:return out|{'status':'identity_mismatch'}
    soup=parse_html(r['html'])
    for el in soup.select('script,style,template,noscript,[hidden],[aria-hidden="true"],[style*="display:none"],[style*="display: none"]'):el.decompose()
    target=normalized(style_title(j['title']))
    headings=soup.select('h1,h2,h3,h4')
    title_nodes=[h for h in headings if normalized(h.get_text(' ',strip=True))==target]
    if len(title_nodes)!=1:return out|{'status':'identity_unproven'}
    out['identity']=True
    # A single distinct job title is required. Use exact site-specific headings,
    # not broad text matches that could come from a list/common recruitment footer.
    def section(label):
        nodes=[h for h in headings if normalized(h.get_text(' ',strip=True))==label]
        return bounded_section(nodes[0]) if len(nodes)==1 else ''
    duty=section(DUTIES); req=section(REQUIRED); pref=section(PREFERRED)
    # Reject list templates: exact section text must be within a common bounded
    # ancestor of the title and both required section headings.
    if not duty or not req:return out|{'status':'detail_scope_unproven'}
    scope=None
    for p in title_nodes[0].parents:
        if p.name in ('body','html','[document]'):break
        if len(p.get_text(' ',strip=True))>35000:continue
        labels={normalized(h.get_text(' ',strip=True)) for h in p.select('h1,h2,h3,h4')}
        if {DUTIES,REQUIRED}<=labels:scope=p;break
    if scope is None:return out|{'status':'detail_scope_unproven'}
    # Extract only categorical evidence, not the full source text.
    exp=re.search(r'경력\s*(\d+)\s*년\s*(이상|이하)',req)
    header_parts=[]
    for el in scope.descendants:
        if el is title_nodes[0]:continue
        if getattr(el,'name',None) in ('h2','h3','h4') and normalized(el.get_text(' ',strip=True)) in (DUTIES,REQUIRED,'서비스를소개해요','우리팀을소개해요'):break
        if isinstance(el,str):header_parts.append(str(el))
    header=clean(' '.join(header_parts))
    employment='unknown'
    if re.search(r'계약직|기간제|정규직\s*전환|인턴',header):employment='nonpermanent_or_mixed'
    elif re.search(r'정규직',header):employment='permanent_text'
    return out|{'status':'matched_detail_review','scope':True,
                'employment':employment,'experience_years':int(exp[1]) if exp else None,
                'experience_bound':('minimum' if exp[2]=='이상' else 'maximum') if exp else None,
                'preferred_section_present':bool(pref),'section_hash':stable_detail_hash(duty+' '+req+' '+pref),
                'old_status':old['detail_status']}

def reference_metrics(expected,found):
    # Never infer exhaustive recall or precision from a non-exhaustive indexed sample.
    expected=set(expected);found=set(found);hits=expected&found
    return {'expected':len(expected),'found':len(hits),'missing':sorted(expected-found),
            'sample_recall':len(hits)/len(expected) if expected else None,'overall_recall':None}
