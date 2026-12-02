"""Conservative public job collector. Source-specific patterns are hypotheses until live-validated.
No login, CAPTCHA evasion, private API, paid API, or application submission.
"""
import argparse, hashlib, json, os, re, sys, time
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urlunsplit, parse_qsl, urlencode
from zoneinfo import ZoneInfo
from concurrent.futures import ThreadPoolExecutor
from bs4 import BeautifulSoup
import requests
from requests.exceptions import RequestException

KST = ZoneInfo('Asia/Seoul')
ROOT = Path(__file__).resolve().parent
TECH = re.compile(r'백\s*엔드|서버|플랫폼|개발|아키텍|클라우드|데이터|디지털|전산|인프라|원장|매매|정산|신용|채권|시스템|솔루션|\b(?:IT|ICT|SW|AI|MSA|SRE|DevOps|DBA)\b|back[- ]?end|server|platform|architect|engineer|software|경력\s*(?:사원|직원|직)?\s*(?:공개)?\s*채용', re.I)
BOILER = re.compile(r'^(?:지원하기|지원서 작성|자세히 보기|채용공고|채용 정보|채용 안내|공고 보기|바로가기|보기|more|apply|jobs|recruit|채용|상세보기|지원|신입|경력|이전|다음|\d+)$', re.I)
BLOCK = re.compile(r'verify (?:you are|that you are) human|access denied|captcha challenge|보안문자를 입력|자동입력 방지문자|로봇이 아닙니다|request blocked|just a moment|비정상적인 접근',re.I)
DATE = re.compile(r'(?<!\d)(20\d{2})[.\-/년 ]\s*(\d{1,2})[.\-/월 ]\s*(\d{1,2})(?:일)?(?!\d)')
DATE_RANGE = re.compile(r'(20\d{2}[.\-/년 ]\s*\d{1,2}[.\-/월 ]\s*\d{1,2}(?:일)?(?:\s+\d{1,2}:\d{2})?)\s*(?:~|～|–|부터|to)\s*(20\d{2}[.\-/년 ]\s*\d{1,2}[.\-/월 ]\s*\d{1,2}(?:일)?(?:\s+\d{1,2}:\d{2})?)',re.I)
ID_KEYS={'id','no','seq','job_id','gh_jid','jobnoticeSn','jobNoticeSn','recruitNoticeSn','recruitId','jobId','idx','zz_jo_num','jo_num'}

def now(): return datetime.now(KST)
def iso(): return now().isoformat(timespec='seconds')
def clean(s): return re.sub(r'\s+',' ',s or '').strip()
def digest(s): return hashlib.sha256(s.encode()).hexdigest()[:20]
def canonical(url):
    p=urlsplit(url); q=parse_qsl(p.query,keep_blank_values=False)
    # Keep unknown identity parameters rather than collapsing different detail URLs.
    keep=[(k,v) for k,v in q if not k.lower().startswith('utm_') and k.lower() not in {'ref','source','fbclid','gclid'}]
    return urlunsplit((p.scheme.lower(),p.netloc.lower(),p.path.rstrip('/') or '/',urlencode(sorted(keep)),''))
def job_key(source,url):
    p=urlsplit(url); q=dict(parse_qsl(p.query))
    if source=='kofia' and 'seq' in q: return 'kofia:'+q['seq']
    if source=='samsung' and 'no' in q: return 'samsung:no:'+q['no']
    if source=='lg' and 'id' in q: return 'lg:'+q['id']
    if source=='toss' and 'job_id' in q: return 'toss:'+q['job_id']
    if source=='naver' and q.get('annoId'): return 'naver:'+q['annoId']
    if source=='kakao':
        m=re.fullmatch(r'/jobs/([A-Za-z0-9_-]+)',p.path.rstrip('/'))
        if m:return 'kakao:'+m[1]
    if source=='hanwha' and q.get('rtSeq'):return 'hanwha:'+q['rtSeq']
    if source=='hyundaicapital':
        m=re.fullmatch(r'/jobs/(RC\d+)',p.path.rstrip('/'))
        if m:return 'hyundaicapital:'+m[1]
    if source=='coupang':
        m=re.search(r'/jobs/(\d+)',p.path)
        if m:return 'coupang:'+m[1]
    # Samsung no and seq may differ, do not conflate without evidence.
    return source+':'+canonical(url)
def public_url(url):
    p=urlsplit(url)
    return not p.username and not p.password and not any(re.search(r'token|secret|password|csrf|session|signature|credential|auth|api.?key',k,re.I) for k,v in parse_qsl(p.query))

def same_source_origin(url,source):
    p=urlsplit(url)
    origins={(urlsplit(x).scheme.lower(),urlsplit(x).netloc.lower()) for x in source['urls']}
    return p.scheme in ('http','https') and (p.scheme.lower(),p.netloc.lower()) in origins and not p.username and not p.password

def allowed(url,source):
    return same_source_origin(url,source) and public_url(url)

def diagnostic_counts(html,base,source):
    """Counts only. Never persist page text, response bodies, session tokens or URLs."""
    soup=parse_html(html)
    selectors='a[href], [data-href], [data-url], [data-link]'
    elements=soup.select(selectors)
    pattern=re.compile(source['detail_pattern'],re.I)
    matching=0; non_anchor=0
    for el in elements:
        raw=next((el.get(k) for k in ('href','data-href','data-url','data-link') if el.get(k)),None)
        if not isinstance(raw,str):continue
        u=urljoin(base,raw)
        if allowed(u,source) and pattern.search(u):
            matching+=1
            if el.name!='a':non_anchor+=1
    return {'link_elements':len(elements),'detail_url_matches':matching,'non_anchor_matches':non_anchor,'headings':len(soup.select('h1,h2,h3,h4')),'embedded_json':len(soup.select('script[type="application/json"],script[type="application/ld+json"]'))}

def parse_html(html): return BeautifulSoup(html,'html.parser')
def block_reason(status,text):
    if status in (401,403,429): return 'http_'+str(status)
    if status is not None and status>=400: return 'http_'+str(status)
    if BLOCK.search(clean(text)[:2000]): return 'challenge_or_block'
    return None

def visible_text(soup):
    # HTTP HTML is not proof of browser visibility.
    for x in soup.select('script,style,noscript,template,[hidden],[aria-hidden="true"]'): x.decompose()
    return clean(soup.get_text(' ',strip=True))

def card_title(a,source):
    # A title nested inside a link is stronger evidence than the entire card.
    h=a.select_one('h1,h2,h3,h4,h5,[data-job-title]')
    title=clean(h.get_text(' ',strip=True)) if h else clean(a.get_text(' ',strip=True) or a.get('aria-label','') or a.get('title',''))
    if source['id']=='naver':
        title=card_discovery_title(title,source)
    if source['id']=='kakao':
        title=re.split(r'\s*영입마감일\s*|\s*회사정보\s*|\s*직원유형\s*',title,maxsplit=1)[0]
    if source['id'] in ('shinhanbank','shinhands','hanati'):
        title=re.sub(r'^(?:진행|마감|접수중)\s+20\d{2}[./-]\d{1,2}[./-]\d{1,2}\s*~\s*20\d{2}[./-]\d{1,2}[./-]\d{1,2}\s*','',title)
    return clean(title)

def extract_links(html,base,source):
    soup=parse_html(html); pattern=re.compile(source['detail_pattern'],re.I); out={}
    for a in soup.select('a[href], [data-href], [data-url], [data-link]'):
        raw=next((a.get(k) for k in ('href','data-href','data-url','data-link') if a.get(k)),None)
        if not isinstance(raw,str):continue
        url=urljoin(base,raw)
        if not allowed(url,source) or not pattern.search(url): continue
        title=card_title(a,source)
        if not title or BOILER.fullmatch(title): continue
        # For row/card context only; never use entire list as a detail page.
        parent=a.find_parent(['tr','li','article']) or a
        context=clean(parent.get_text(' ',strip=True))[:600]
        key=job_key(source['id'],url)
        out[key]={'id':key,'source':source['id'],'group':source['group'],'source_name':source['name'],'title':title[:240],'url':url.split('#')[0], 'list_context_hash':digest(context), 'related':bool(TECH.search(title+' '+context)), 'listed':True, 'list_url':base,'discovery':'list','list_date_hint':date_iso(context) if source.get('association') else None}
    return list(out.values())

def json_job_links(payload,base,source):
    """Only explicit public detail URLs paired with a job title in the same record.
    No private endpoints, guessed IDs, credentials or response bodies are saved."""
    out={}; stack=[payload]; examined=0
    pattern=re.compile(source['detail_pattern'],re.I)
    while stack and examined<20000:
        x=stack.pop();examined+=1
        if isinstance(x,list):
            stack.extend(x[:3000]);continue
        if not isinstance(x,dict):continue
        title=next((x[k] for k in ('annoSubject','jobTitle','jobName','postingTitle','recruitTitle','title','subject','name') if isinstance(x.get(k),str) and clean(x[k])),None)
        raw=next((x[k] for k in ('jobDetailLink','detailUrl','detailURL','postingUrl','jobUrl','url','href','link','detailLink') if isinstance(x.get(k),str) and clean(x[k])),None)
        if title and raw:
            u=urljoin(base,raw);p=urlsplit(u)
            sensitive=any(re.search(r'token|secret|password|csrf|session|signature|credential|auth|api.?key',k,re.I) for k,v in parse_qsl(p.query))
            if not sensitive and allowed(u,source) and pattern.search(u) and not BOILER.fullmatch(clean(title)):
                key=job_key(source['id'],u)
                out[key]={'id':key,'source':source['id'],'group':source['group'],'source_name':source['name'],'title':clean(title)[:240],'url':u.split('#')[0],'related':bool(TECH.search(clean(title))),'listed':True,'list_url':base,'discovery':'public_json_link','list_date_hint':None}
        stack.extend(v for v in x.values() if isinstance(v,(dict,list)))
    return list(out.values())

def extract_result(result,source):
    out={j['id']:j for j in extract_links(result['html'],result['url'],source)}
    for j in result.get('json_links',[]):
        out.setdefault(j['id'],j)
    # Public embedded JSON may contain explicit link/title pairs as well.
    for script in parse_html(result['html']).select('script[type="application/json"],script[type="application/ld+json"]'):
        try:
            raw=script.string or script.get_text()
            if len(raw)>2000000:continue
            for j in json_job_links(json.loads(raw),result['url'],source):out.setdefault(j['id'],j)
        except (TypeError,ValueError):pass
    return list(out.values())

def public_card_candidate(text,source):
    """Identify job-list cards, not login, apply, navigation or generic buttons."""
    text=clean(text)
    if not 8<=len(text)<=800 or BOILER.fullmatch(text):return False
    if re.search(r'^(?:로그인|회원가입|지원하기|지원서 작성|입사지원|save|apply|login|sign in)(?:\s|$)',text,re.I):return False
    if re.search(r'지원하기|입사지원|지원서\s*작성|회원가입|로그인|신청하기',text):return False
    if source['id']=='naver':
        return bool(re.search(r'모집\s*(?:부서|분야|경력|기간)',text) and re.search(r'근로\s*조건|모집\s*기간',text))
    if source['id']=='samsung':
        return bool(re.search(r'경력|채용',text) and (DATE_RANGE.search(text) or re.search(r'모집\s*기간|채용\s*기간|D\s*-\s*\d+',text)))
    return False

def card_discovery_title(text,source):
    text=clean(text)
    if source['id']=='naver':return clean(re.split(r'\s*모집\s*(?:부서|분야|경력|기간)',text,maxsplit=1)[0])
    return clean(re.split(r'\s*20\d{2}[./-]\d{1,2}[./-]\d{1,2}|\s*D\s*-\s*\d+',text,maxsplit=1)[0])

def observed_navigation_job(title,url,base,source):
    if not title or BOILER.fullmatch(title) or not allowed(url,source) or not re.search(source['detail_pattern'],url,re.I):return None
    return {'id':job_key(source['id'],url),'source':source['id'],'group':source['group'],'source_name':source['name'],'title':title[:240],'url':url.split('#')[0],'related':bool(TECH.search(title)),'listed':True,'list_url':base,'discovery':'public_card_navigation','list_date_hint':None}

def page_fingerprint(jobs):
    return digest('|'.join(sorted(j['id'] for j in jobs))) if jobs else None

def next_links(html,base,source):
    soup=parse_html(html); links=[]
    for a in soup.select('a[href]'):
        txt=clean(a.get_text(' ',strip=True)); rel=a.get('rel',[]); label=clean(a.get('aria-label','')+' '+a.get('title',''))
        if not ('next' in rel or re.fullmatch(r'다음(?: 페이지)?|Next|›|»|[2-9]|\d{2}',txt,re.I) or re.search('다음 페이지|next page',label,re.I)): continue
        url=urljoin(base,a['href']); p=urlsplit(url); b=urlsplit(base)
        if allowed(url,source) and p.path==b.path and p.query and url!=base: links.append(url)
    return list(dict.fromkeys(links))

class Fetcher:
    def __init__(self,browser=True): self.browser=browser; self.pw=None; self.chromium=None
    def close(self):
        if self.chromium: self.chromium.close()
        if self.pw: self.pw.stop()
    def http(self,url):
        try:
            r=requests.get(url,timeout=(6,12),headers={'User-Agent':'JobWatch/0.1 (public recruitment monitoring)'})
            return {'url':r.url,'html':r.text,'status':r.status_code,'method':'http','error':block_reason(r.status_code,BeautifulSoup(r.text,'html.parser').get_text(' ',strip=True))}
        except RequestException as e: return {'url':url,'html':'','status':None,'method':'http','error':type(e).__name__}
    def click_public_cards(self,page,source,base):
        """Follow visible job cards only. Never click apply/login or replay handlers.
        Each navigation must yield an actual public detail URL. A bounded sample is
        deliberately partial, and no DOM or network payload is persisted."""
        if source['id'] not in ('samsung','naver'):return [],0
        if not allowed(page.url,source) or re.search(source['detail_pattern'],page.url,re.I):return [],0
        selector='a, [role="link"], [onclick]:not(button):not(input)'
        try:
            cards=page.locator(selector).evaluate_all("""els=>els.filter(e=>e.getClientRects().length>0&&!e.closest('form')&&!e.querySelector('button, input, [role="button"]')).map(e=>({text:(e.innerText||'').trim(),tag:e.tagName})).filter(x=>x.text.length>=8&&x.text.length<=800)""")
        except Exception:return [],0
        texts=list(dict.fromkeys(x['text'] for x in cards if public_card_candidate(x['text'],source)))
        # Prefer relevant cards; the limit is a discovery budget, never a total count.
        texts.sort(key=lambda t:not bool(TECH.search(card_discovery_title(t,source))))
        out={};attempted=0;end=time.monotonic()+45
        for text in texts[:8]:
            if time.monotonic()>end:break
            title=card_discovery_title(text,source)
            if not TECH.search(title):continue
            try:
                # Reopen the same public list after each detail visit; no synthetic handler execution.
                if page.url!=base:
                    page.goto(base,wait_until='domcontentloaded',timeout=9000)
                candidate=page.locator(selector).filter(has_text=re.compile(r'^\s*'+r'\s+'.join(re.escape(x) for x in text.split())+r'\s*
        if not self.browser: return {'url':url,'html':'','status':None,'method':'js','error':'browser_disabled'}
        page=None
        try:
            if not self.chromium:
                from playwright.sync_api import sync_playwright
                self.pw=sync_playwright().start();self.chromium=self.pw.chromium.launch(headless=True)
            page=self.chromium.new_page(); responses=[]; found={}
            def observe(req):
                # Observe completed first-party responses delivered by normal, anonymous
                # navigation. A browser-generated CSRF query is not replayed or stored.
                # Detail links still undergo allowed() and public_url() independently.
                if not source or len(responses)>=50 or req.resource_type not in ('xhr','fetch'):return
                try:
                    r=req.response()
                    if r and same_source_origin(r.url,source) and r.status==200 and 'json' in r.headers.get('content-type','').lower():
                        responses.append(r)
                except Exception:pass
            page.on('requestfinished',observe)
            response=page.goto(url,wait_until='domcontentloaded',timeout=20000)
            status=response.status if response else None
            end=time.monotonic()+12
            processed=0
            while True:
                text=page.locator('body').inner_text(timeout=3000)
                error=block_reason(status,text)
                if not error and source and allowed(page.url,source):
                    while processed<len(responses):
                        r=responses[processed];processed+=1
                        try:
                            if int(r.headers.get('content-length','0') or 0)>2000000:continue
                            body=r.body()
                            if len(body)>2000000:continue
                            for j in json_job_links(json.loads(body),page.url,source):found[j['id']]=j
                        except Exception:pass
                result={'url':page.url,'html':page.content(),'status':status,'method':'js','error':error,'visible':text,'json_links':list(found.values()),'public_json_links':len(found),'public_json_responses':len(responses)}
                if error:return result
                if accept and accept(result):return result
                if time.monotonic()>=end:
                    if source and source['id'] in ('samsung','naver') and not re.search(source['detail_pattern'],url,re.I) and allowed(page.url,source):
                        extra,attempted=self.click_public_cards(page,source,result['url'])
                        result['json_links']+=extra
                        result['card_navigation_attempted']=attempted
                        result['card_navigation_found']=len(extra)
                    return result
                page.wait_for_timeout(500)
        except Exception as e: return {'url':url,'html':'','status':None,'method':'js','error':str(e).split('\n')[0][:160]}
        finally:
            if page: page.close()
    def fetch(self,url,accept,source=None):
        h=self.http(url)
        if h['error'] and (h['error'] in ('http_401','http_403','http_404','http_410','http_429','challenge_or_block')): return h, [h['method']+':'+h['error']]
        if not h['error'] and accept(h): return h,['http:accepted']
        if not self.browser: return h,['http:'+str(h['error'] or 'insufficient_content'),'js:disabled']
        j=self.render(url,accept,source)
        # Preserve observed HTTP evidence if the browser fallback itself failed.
        if j['error'] and not h['error'] and source and allowed(h['url'],source) and extract_result(h,source):
            return h,['http:partial_content','js:'+str(j['error'])]
        return j,['http:'+str(h['error'] or 'insufficient_content'),'js:'+str(j['error'] or ('accepted' if accept(j) else 'insufficient_content'))]

def collect_source(source,browser=True):
    f=Fetcher(browser); records={}; audit=[]; pages=0; pagination_unverified=True
    try:
        queue=list(source['urls']); visited=set(); fingerprints=set(); limit=source.get('max_pages',4)+len(queue)-1; deadline=time.monotonic()+120
        while queue and pages<limit and time.monotonic()<deadline:
            url=queue.pop(0)
            if url in visited: continue
            visited.add(url); pages+=1
            def accept(x):
                if not allowed(x['url'],source):return False
                return bool((fp:=page_fingerprint(extract_result(x,source))) and fp not in fingerprints)
            result,attempts=f.fetch(url,accept,source)
            found=extract_result(result,source) if not result['error'] and allowed(result['url'],source) else []
            fp=page_fingerprint(found)
            repeated=bool(fp and fp in fingerprints)
            if fp:fingerprints.add(fp)
            added=sum(j['id'] not in records for j in found)
            for j in found: records.setdefault(j['id'],j)
            # Do not follow pagination from a page that only repeats the last set.
            nxt=next_links(result['html'],result['url'],source) if found and not repeated else []
            if source.get('association') and found:
                # The official board's page query parameter is documented by visible pagination links.
                # Continue only if it was observed or the next page link is already present.
                nxt=sorted(nxt,key=lambda u:int(dict(parse_qsl(urlsplit(u).query)).get('page','999')) if dict(parse_qsl(urlsplit(u).query)).get('page','999').isdigit() else 999)
            if repeated and not added:
                # Keep independent configured entry points, discard repeated pagination chain.
                queue=[v for v in queue if v in source['urls']]
            queue += [v for v in nxt if v not in visited and v not in queue]
            audit.append({'url':url,'final_url':result['url'] if allowed(result['url'],source) else None,'attempts':attempts,'items':len(found),'new_unique':added,'repeated_page':repeated,'public_json_links':result.get('public_json_links',0),'public_json_responses':result.get('public_json_responses',0),'card_navigation_attempted':result.get('card_navigation_attempted',0),'card_navigation_found':result.get('card_navigation_found',0),'diagnostics':diagnostic_counts(result['html'],result['url'],source) if not result['error'] and allowed(result['url'],source) else {},'list_fingerprint':fp,'error':result['error'] or ('repeated_page_no_progress' if repeated else 'no_identifiable_job_links' if not found else None)})
            time.sleep(.5)
        # No count/absence guarantee: link-based page traversal can miss JS-only pagination or titles.
        return list(records.values()), {'source':source['id'],'name':source['name'],'group':source['group'],'pages_attempted':pages,'identified':len(records),'related':sum(j['related'] for j in records.values()),'status':'partial_list' if records else 'not_collected','pagination_exhaustive':False,'queue_remaining':len(queue),'attempts':audit,'minimum_pages_target':source.get('min_pages'),'minimum_pages_with_items_met':len({a['list_fingerprint'] for a in audit if a['items']>0})>=source.get('min_pages',1),'unique_pages':len(fingerprints),'repeated_pages':sum(a['repeated_page'] for a in audit)}
    finally: f.close()

def date_iso(s):
    m=DATE.search(s)
    if not m: return None
    try: return datetime(int(m[1]),int(m[2]),int(m[3]),tzinfo=KST).date().isoformat()
    except ValueError: return None

def stable_detail_hash(body):
    # Ignore presentation-only counter updates, never remove absolute dates or requirements.
    body=re.sub(r'(?<![A-Za-z0-9])D\s*[-+]\s*\d+\b','',body,flags=re.I)
    body=re.sub(r'(?:조회수|조회 수|스크랩 수)\s*[:：]?\s*[\d,]+','',body)
    return digest(clean(body))

def detail_metadata(result,job,source):
    html=result['html']; soup=parse_html(html); text=visible_text(parse_html(html)); out={'detail_status':'unverified','employment':'unknown','deadline':None,'deadline_time':None,'posted_date':None,'start_date':None,'workplace':None,'technologies':[], 'experience':None,'application':'unverified','review_needed':True,'detail_hash':None}
    if result['error'] or not allowed(result['url'],source): return out
    if job_key(source['id'],result['url'])!=job['id']: return out|{'detail_status':'identity_mismatch'}
    # Use JobPosting JSON-LD only if URL/identity is compatible with current detail. Never infer from footer.
    schemas=[]
    for script in soup.find_all('script',type='application/ld+json'):
        try:
            obj=json.loads(script.string or script.get_text())
            vals=obj if isinstance(obj,list) else obj.get('@graph',[obj]) if isinstance(obj,dict) else []
            schemas += [x for x in vals if isinstance(x,dict) and ('JobPosting' in ([x.get('@type')] if isinstance(x.get('@type'),str) else x.get('@type',[])))]
        except (ValueError,TypeError): pass
    # Normalize title matching; if the candidate came from a list, require it in a real heading or JobPosting title.
    norm=lambda s: re.sub(r'[^0-9a-z가-힣]','',s.lower())
    title=job['title']
    if source['id']=='kakao':title=re.split(r'\s*영입마감일\s*|\s*회사정보\s*|\s*직원유형\s*',title,maxsplit=1)[0]
    if source['id'] in ('shinhanbank','shinhands','hanati'):
        title=re.sub(r'^(?:진행|마감|접수중)\s+20\d{2}[./-]\d{1,2}[./-]\d{1,2}\s*~\s*20\d{2}[./-]\d{1,2}[./-]\d{1,2}\s*','',title)
    target=norm(title)
    headings=[clean(h.get_text(' ',strip=True)) for h in soup.select('h1,h2,h3,h4')]
    def matches(s):
        n=norm(s)
        return bool(n and target and len(target)>=5 and (target==n or (len(target)>=10 and target in n) or (len(n)>=10 and n in target)))
    schema=next((x for x in schemas if matches(str(x.get('title',''))) and (not x.get('url') or job_key(source['id'],urljoin(result['url'],str(x['url'])))==job['id'])),None)
    if not (schema or any(matches(h) for h in headings)): return out|{'detail_status':'identity_unproven'}
    # Visible DOM text can still include hidden/common menu text; do not assert live apply button here.
    scope=next((h.find_parent('article') or h.find_parent('main') for h in soup.select('h1,h2,h3,h4') if matches(h.get_text(' ',strip=True)) and (h.find_parent('article') or h.find_parent('main'))),None)
    body=clean(scope.get_text(' ',strip=True)) if scope else ''
    if schema: body=clean(BeautifulSoup(str(schema.get('description','')),'html.parser').get_text(' ',strip=True)) or body
    if not body:
        # Some hiring vendors lack semantic main/article. Accept a bounded heading
        # ancestor only if it contains job-specific responsibility and qualification sections.
        for h in soup.select('h1,h2,h3,h4'):
            if not matches(h.get_text(' ',strip=True)):continue
            for parent in list(h.parents)[:6]:
                if parent.name in ('body','html','[document]'):break
                candidate=clean(parent.get_text(' ',strip=True))
                if 80<=len(candidate)<=28000 and re.search(r'업무\s*(?:내용|소개)|주요\s*업무|직무\s*소개|합류하면\s*함께\s*할\s*업무|responsibilit',candidate,re.I) and re.search(r'지원\s*자격|자격\s*요건|필수\s*조건|이런\s*분과\s*함께하고\s*싶어요|qualifications?|requirements?',candidate,re.I):
                    body=candidate;break
            if body:break
    if len(body)<80: return out|{'detail_status':'detail_scope_unproven'}
    employment='unknown'
    e=str(schema.get('employmentType','')) if schema else ''
    # Generic interview-process boilerplate is not the job's employment type.
    employment_body=re.split(r'전형\s*(?:절차|단계|안내)|채용\s*(?:프로세스|절차)|유의\s*[/·]?\s*참고\s*사항|application process',body,maxsplit=1,flags=re.I)[0]
    if re.search(r'계약직|기간제|정규직\s*전환|시용.{0,30}평가|\b(?:CONTRACTOR|TEMPORARY|INTERN)\b',e+' '+employment_body,re.I): employment='nonpermanent_or_mixed'
    elif re.search(r'정규직|(?:고용형태|직원유형|근로조건)\s*[:：]?\s*정규',employment_body): employment='permanent_text'
    elif 'FULL_TIME' in e: employment='full_time_only_not_permanent_proof'
    start=deadline=posted=deadline_time=None
    if schema:
        posted=date_iso(str(schema.get('datePosted','')));deadline=date_iso(str(schema.get('validThrough','')))
        raw_deadline=str(schema.get('validThrough',''))
        if 'T' in raw_deadline:
            try:
                dt=datetime.fromisoformat(raw_deadline.replace('Z','+00:00'))
                if dt.tzinfo: dt=dt.astimezone(KST); deadline=dt.date().isoformat();deadline_time=dt.strftime('%H:%M KST')
            except ValueError:pass
    m=DATE_RANGE.search(body)
    if m:
        start=date_iso(m[1]);deadline=deadline or date_iso(m[2])
        tm=re.search(r'(\d{1,2}:\d{2})',m[2]);deadline_time=deadline_time or (tm[1] if tm else None)
    tech=[t for t in ['Java','Kotlin','Spring','Kafka','AWS','EKS','Kubernetes','MSA','DDD','Redis','SQL','Terraform','Prometheus','Grafana'] if re.search(r'(?<!\w)'+re.escape(t)+r'(?!\w)',body,re.I)]
    exp=re.search(r'(?:경력|유관경력|관련경력)\s*(?:약\s*)?\d+\s*(?:~\s*\d+\s*)?년\s*(?:이상|이하|내외)?',body)
    location=None; country=None
    if schema:
        loc=schema.get('jobLocation');loc=loc[0] if isinstance(loc,list) and loc else loc
        if isinstance(loc,dict):
            addr=loc.get('address',{});location=clean(' '.join(str(addr.get(k,'')) for k in ('addressCountry','addressRegion','addressLocality','streetAddress'))) if isinstance(addr,dict) else clean(str(addr))
            if isinstance(addr,dict):
                country=addr.get('addressCountry')
                if isinstance(country,dict):country=country.get('name') or country.get('@id')
    if not location:
        mloc=re.search(r'(?:근무지|근무지역|근무장소)\s*[:：]?\s*([^|]{2,90}?)(?=\s+(?:고용형태|모집기간|지원자격|자격요건|경력|주요업무|업무내용|전형절차|채용 시)|$)',employment_body)
        if mloc:location=clean(mloc[1])
    geo='unknown'
    if isinstance(country,str) and country.strip():
        geo='korea' if country.strip().upper() in {'KR','KOR','KOREA','SOUTH KOREA','REPUBLIC OF KOREA','대한민국','한국'} else 'outside_korea'
    elif location and re.search(r'대한민국|서울|경기|판교|성남|여의도|광화문|상암|South Korea|Seoul|Pangyo',location,re.I):geo='korea'
    elif location and re.search(r'\b(?:USA|Seattle|Singapore|Taiwan|Tokyo|Shanghai|Beijing|India|China|United States|Japan)\b',location,re.I):geo='outside_korea'
    out.update(workplace_country=country,geography=geo)
    out.update(detail_status='matched_detail_review',employment=employment,deadline=deadline,deadline_time=deadline_time,posted_date=posted,start_date=start,workplace=location or None,technologies=tech,experience=exp[0] if exp else None,detail_hash=stable_detail_hash(body),detail_hash_version=2)
    if deadline and deadline<now().date().isoformat(): out['application']='deadline_passed_extension_unverified'
    elif deadline and deadline==now().date().isoformat() and deadline_time:
        try:
            m=re.match(r'^(\d{1,2}):(\d{2})',deadline_time)
            if m and now().hour*60+now().minute>=int(m[1])*60+int(m[2]):
                out['application']='deadline_passed_extension_unverified'
        except (ValueError,TypeError):pass
    # Every machine extracted job stays review_needed; scope cannot prove active application control.
    return out

def verify_jobs(source,jobs,browser,cap):
    f=Fetcher(browser); out=[]
    try:
        deadline=time.monotonic()+90
        for j in jobs[:cap]:
            if time.monotonic()>deadline:break
            accept=lambda r: detail_metadata(r,j,source)['detail_status']=='matched_detail_review'
            result,attempts=f.fetch(j['url'],accept,source)
            meta=detail_metadata(result,j,source)
            out.append(j|meta|{'detail_attempts':attempts,'detail_checked_at':iso(),'final_url':result['url'] if allowed(result['url'],source) else None});time.sleep(.4)
        return out
    finally: f.close()

def previous_geography(j):
    current=j.get('geography')
    return current if current and current!='unknown' else (j.get('previous_verified') or {}).get('geography') or current

def carry_watchlist(old, by_id, sources, today):
    """Recheck older related jobs even when missing from an incomplete listing."""
    cutoff=(today-timedelta(days=7)).isoformat()
    for key,prev in old.get('jobs',{}).items():
        if key in by_id or not prev.get('related') or prev.get('source') not in sources or previous_geography(prev)=='outside_korea':
            continue
        source=sources[prev['source']]
        if not allowed(prev.get('url',''),source):
            continue
        deadline=prev.get('deadline') or (prev.get('previous_verified') or {}).get('deadline')
        if deadline and deadline<cutoff:
            continue
        j={k:prev[k] for k in ('id','source','group','source_name','title','url','related') if k in prev}
        by_id[key]=j|{'listed':False,'discovery':'history_recheck'}
    return by_id

def prioritize_jobs(jobs, old):
    """Alternate new and historical jobs; rotate old jobs by last attempted time."""
    known=old.get('jobs',{})
    fresh=sorted((j for j in jobs if j['id'] not in known),key=lambda j:(not j['listed'],j['title']))
    existing=sorted((j for j in jobs if j['id'] in known),key=lambda j:(known[j['id']].get('last_detail_attempt_at') or known[j['id']].get('detail_checked_at') or '',not j['listed'],j['title']))
    result=[]
    for i in range(max(len(fresh),len(existing))):
        if i<len(fresh):result.append(fresh[i])
        if i<len(existing):result.append(existing[i])
    return result

def merge_state(old,current,stamp):
    records=dict(old.get('jobs',{})); changes=[]
    for j in current:
        key=j['id']; prev=records.get(key); n=dict(j)
        n['first_seen']=prev['first_seen'] if prev else stamp
        n['last_seen']=stamp if j.get('listed') else (prev or {}).get('last_seen')
        n['last_detail_attempt_at']=j.get('detail_checked_at') or (prev or {}).get('last_detail_attempt_at') or (prev or {}).get('detail_checked_at')
        n['last_observed_at']=stamp if j.get('listed') or j.get('detail_status')=='matched_detail_review' else (prev or {}).get('last_observed_at') or (prev or {}).get('last_seen')
        n['last_record_update_at']=stamp
        if prev and j.get('detail_status')!='matched_detail_review' and prev.get('detail_status')=='matched_detail_review':
            # Retain historical evidence separately, never mistake it for current proof.
            n['previous_verified']={k:prev.get(k) for k in ('detail_checked_at','employment','deadline','deadline_time','technologies','workplace','workplace_country','geography','experience','posted_date','detail_hash','detail_hash_version')}
        elif prev and prev.get('previous_verified') and j.get('detail_status')!='matched_detail_review':
            n['previous_verified']=prev['previous_verified']
        if prev is None: event='first_discovered' if j.get('listed') else 'web_first_checked' if j.get('discovery')=='web_discovery' else 'seed_first_checked'
        elif j.get('detail_hash') and (prev.get('detail_hash') or (prev.get('previous_verified') or {}).get('detail_hash')) and j.get('detail_hash_version')==(prev.get('detail_hash_version') if prev.get('detail_hash') else (prev.get('previous_verified') or {}).get('detail_hash_version')) and j['detail_hash']!=(prev.get('detail_hash') or (prev.get('previous_verified') or {}).get('detail_hash')): event='detail_changed_review'
        elif j.get('detail_status')=='matched_detail_review' and prev.get('detail_status')!='matched_detail_review': event='detail_recovered'
        elif j.get('listed') and not prev.get('last_seen'): event='first_list_discovery'
        else: event=None
        if event: changes.append({'event':event,'id':key,'title':n['title'],'url':n['url'],'observed_at':stamp})
        if prev and j.get('listed') and not prev.get('last_seen') and event!='first_list_discovery':
            changes.append({'event':'first_list_discovery','id':key,'title':n['title'],'url':n['url'],'observed_at':stamp})
        records[key]=n
    # No destructive deletions or closure inference if a source fails or list is partial.
    return {'jobs':records,'updated_at':stamp},changes

def atomic_json(path,obj):
    path.parent.mkdir(parents=True,exist_ok=True);tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding='utf-8');tmp.replace(path)

def run(args):
    cfg=json.loads(Path(args.config).read_text());sources=cfg['sources'];stamp=iso();outdir=Path(args.output);outdir.mkdir(parents=True,exist_ok=True)
    statefile=outdir/'state.json';old=json.loads(statefile.read_text()) if statefile.exists() else {'jobs':{}}
    alljobs=[];audits=[]
    def collect(s):
        try:return collect_source(s,not args.no_browser)
        except Exception as e:return [],{'source':s['id'],'name':s['name'],'group':s['group'],'status':'failed','error':str(e)[:200],'identified':0,'related':0,'pagination_exhaustive':False}
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        for records,audit in pool.map(collect,sources):alljobs+=records;audits.append(audit)
    # Exact known links are independent checks, never labelled newly posted or listed unless actually seen.
    by_id={j['id']:j for j in alljobs};sm={s['id']:s for s in sources}
    for seed in cfg.get('seed_details',[]):
        s=sm[seed['source']];key=job_key(s['id'],seed['url']);by_id.setdefault(key,{'id':key,'source':s['id'],'group':s['group'],'source_name':s['name'],'title':seed['title'],'url':seed['url'],'related':True,'listed':False,'discovery':'seed'})
    # Supplemental official links found by the reporting/search pass. Do not trust
    # metadata as live proof; only fetch URLs covered by an existing public source.
    supplemental=[]
    supplement_file=outdir/'web_discoveries.json'
    if supplement_file.exists():
        try:
            supplement=json.loads(supplement_file.read_text())
            supplemental=[x for x in supplement.get('jobs',{}).values() if isinstance(x,dict) and isinstance(x.get('url'),str) and isinstance(x.get('title'),str)]
        except (ValueError,TypeError,AttributeError) as e:
            print('Supplemental index unreadable:',type(e).__name__)
    unmatched=[]
    for entry in supplemental:
        u=entry['url']
        s=next((s for s in sources if allowed(u,s) and re.search(s['detail_pattern'],u,re.I)),None)
        if not s:
            unmatched.append({'title':entry['title'],'url':u,'company':entry.get('company'),'last_checked_at':entry.get('last_checked_at'),'status':'web_review_only'})
            continue
        deadline=entry.get('deadline')
        if isinstance(deadline,str) and re.fullmatch(r'20\d{2}-\d{2}-\d{2}',deadline) and deadline<(now().date()-timedelta(days=7)).isoformat():
            continue
        key=job_key(s['id'],u)
        by_id.setdefault(key,{'id':key,'source':s['id'],'group':s['group'],'source_name':s['name'],'title':entry['title'],'url':u,'related':True,'listed':False,'discovery':'web_discovery'})
    carry_watchlist(old,by_id,sm,now().date())
    alljobs=list(by_id.values());by_source={s['id']:[] for s in sources}
    for j in alljobs:
        if j['related']:by_source[j['source']].append(j)
    for sid,jobs in by_source.items():by_source[sid]=prioritize_jobs(jobs,old)
    def check(s):
        try:return verify_jobs(s,by_source[s['id']],not args.no_browser,args.detail_cap)
        except Exception:return []
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        checked=[j for batch in pool.map(check,sources) for j in batch]
    for j in checked: by_id[j['id']]=j
    # Record a capped/unattempted detail distinctly.
    current=list(by_id.values()); checked_ids={j['id'] for j in checked}
    for j in current:
        if j['id'] not in checked_ids:j['detail_status']='not_attempted'
    state,changes=merge_state(old,current,stamp);atomic_json(statefile,state)
    report={'generated_at':iso(),'started_at':stamp,'mode':args.mode,'source_count':len(sources),'list_sources_with_items':sum(a.get('identified',0)>0 for a in audits),'list_coverage_proven':False,'overall_recall':None,'unconfigured':cfg.get('unconfigured',[]),'audits':audits,'changes':changes,'candidates':[state['jobs'][j['id']] for j in current if j['related']],'baseline':not bool(old.get('jobs')),'verification_policy':'All candidates require human/AI official detail and current application review; no automated confirmed-active assertions.'}
    # Full cumulative state is separate from this run; stale records are never proof of active hiring.
    report['run_id']=os.environ.get('GITHUB_RUN_ID')
    report['code_sha']=os.environ.get('GITHUB_SHA')
    report['supplemental_web_count']=len(supplemental)
    report['web_review_only']=unmatched
    report['stored_job_count']=len(state['jobs'])
    report['stored_related_count']=sum(bool(j.get('related')) for j in state['jobs'].values())
    report['history_recheck_count']=sum(j.get('discovery')=='history_recheck' and j.get('detail_checked_at') is not None for j in current)
    report['existing_detail_recheck_count']=sum(j['id'] in old.get('jobs',{}) for j in checked)
    report['new_detail_check_count']=sum(j['id'] not in old.get('jobs',{}) for j in checked)
    report['detail_attempt_count']=len(checked)
    report['detail_matched_count']=sum(j.get('detail_status')=='matched_detail_review' for j in checked)
    report['excluded_outside_korea']=[{'id':j['id'],'title':j['title'],'url':j['url'],'workplace':j.get('workplace') or (j.get('previous_verified') or {}).get('workplace')} for j in report['candidates'] if previous_geography(j)=='outside_korea']
    report['candidates']=[j for j in report['candidates'] if previous_geography(j)!='outside_korea']
    report['collection_status']='partial' if report['list_sources_with_items'] else 'no_lists_collected'
    report['source_link_coverage']=round(report['list_sources_with_items']/len(sources),4) if sources else None
    report['detail_match_rate']=round(report['detail_matched_count']/report['detail_attempt_count'],4) if report['detail_attempt_count'] else None
    report['watchlist']=[{'id':j['id'],'title':j['title'],'url':j['url'],'source':j['source'],'first_seen':j.get('first_seen'),'last_seen':j.get('last_seen'),'last_detail_attempt_at':j.get('last_detail_attempt_at') or j.get('detail_checked_at'),'status':'not_observed_this_run'} for j in state['jobs'].values() if j.get('related') and j['id'] not in by_id]
    atomic_json(outdir/'latest.json',report)
    # Small, structured reporting index; full records and evidence remain in latest/state.
    fields=('id','source','source_name','group','title','url','listed','discovery','first_seen','last_seen','detail_status','employment','deadline','deadline_time','posted_date','workplace','geography','experience','technologies','application','last_detail_attempt_at','detail_checked_at','previous_verified')
    index={k:report[k] for k in ('generated_at','started_at','mode','run_id','code_sha','collection_status','source_count','list_sources_with_items','source_link_coverage','detail_attempt_count','detail_matched_count','detail_match_rate','overall_recall','stored_job_count','stored_related_count','supplemental_web_count','history_recheck_count','unconfigured','baseline','changes','watchlist','web_review_only','excluded_outside_korea')}
    index['audits']=[{k:a.get(k) for k in ('source','name','group','identified','related','status','unique_pages','repeated_pages','minimum_pages_with_items_met')}|{'errors':list(dict.fromkeys(([a['error']] if a.get('error') else [])+[x.get('error') for x in a.get('attempts',[]) if x.get('error')]))} for a in audits]
    index['candidates']=[{k:j[k] for k in fields if k in j and j[k] is not None} for j in report['candidates']]
    # Keep scheduled windows separate from manual runs. Persist recent event history
    # so repeated executions between reports do not erase earlier discoveries.
    index['existing_detail_recheck_count']=report['existing_detail_recheck_count']
    index['new_detail_check_count']=report['new_detail_check_count']
    events_path=outdir/'recent_events.json'
    prior_events=[]
    if events_path.exists():
        try: prior_events=json.loads(events_path.read_text()).get('events',[])
        except (ValueError,TypeError,AttributeError):pass
    else:
        # Bootstrap the new index from retained snapshots, not from current-list guesses.
        for path in sorted((outdir/'history').glob('*/*.json'))[-30:]:
            try:
                old_report=json.loads(path.read_text())
                for event in old_report.get('changes',[]):
                    prior_events.append(event|{'observed_at':event.get('observed_at') or old_report.get('started_at')})
            except (ValueError,TypeError,AttributeError,OSError):pass
    cutoff=(now()-timedelta(days=7)).isoformat(timespec='seconds')
    events={}
    for e in prior_events+changes:
        if not isinstance(e,dict) or not isinstance(e.get('observed_at'),str) or e['observed_at']<cutoff:continue
        events[(e.get('id'),e.get('event'),e['observed_at'])]=e
    recent=sorted(events.values(),key=lambda e:e['observed_at'])
    atomic_json(events_path,{'generated_at':report['generated_at'],'window_days':7,'events':recent})
    atomic_json(outdir/'report_index.json',index)
    if args.mode in ('morning','evening'):
        atomic_json(outdir/('report_'+args.mode+'.json'),index)
    # Per-run immutable audit history; keep only public metadata and explicit uncertainty.
    history_path=outdir/'history'/now().strftime('%Y-%m-%d')/(now().strftime('%H%M%S%f')+'_'+args.mode+'.json')
    atomic_json(history_path,report)
    lines=[f"# 채용 수집 스냅샷 — {report['generated_at']}",f"- 소스: {report['list_sources_with_items']}/{len(sources)}에서 개별 링크 발견 (목록 전수 확인율 아님)",f"- 기준선 첫 실행: {report['baseline']}",f"- 누적 {report['stored_job_count']}건 / 기술 관련 {report['stored_related_count']}건 / 기존 목록 미노출 재확인 {report['history_recheck_count']}건",'- 전체 공고 발견율: 측정 불가 / 모든 후보는 공식 재검증 필요','', '## 신규 발견 및 변경 후보']
    index={c['id']:c for c in report['candidates']}
    for e in changes:
        if e['id'] in index:lines.append(f"- {e['event']} | [{e['title']}]({e['url']})")
    lines+=['','## 전체 관련 후보 (현재 실행에서 관찰)']
    for j in report['candidates']:lines.append(f"- [{j['title']}]({j['url']}) | {j['source_name']} | {j.get('detail_status')} | {j.get('employment','unknown')} | 마감 {j.get('deadline') or '미확인'}")
    lines+=['','## 정보원 실패/확인 상태']+[f"- {a['name']}: {a['status']} / {a.get('identified',0)}건" for a in audits]+['','## 별도 공식 소스 미구성']+['- '+x for x in report['unconfigured']]
    (outdir/'latest.md').write_text('\n'.join(lines)+'\n',encoding='utf-8');print('\n'.join(lines[:12]))
    # Fail CI visibly if no source yielded records, but persist audit output before caller exits.
    return 2 if not report['list_sources_with_items'] else 0

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--config',default=str(ROOT/'sources.json'));p.add_argument('--output',default=str(ROOT/'data'));p.add_argument('--mode',choices=['morning','evening','manual'],default='manual');p.add_argument('--workers',type=int,default=4);p.add_argument('--detail-cap',type=int,default=6);p.add_argument('--no-browser',action='store_true');sys.exit(run(p.parse_args()))
))
                if candidate.count()!=1 or not candidate.first.is_visible():continue
                if candidate.first.evaluate("e=>!!e.closest('form')||!!e.querySelector('button,input,[role=button]')"):continue
                before=page.url
                if not allowed(before,source):break
                if block_reason(None,page.locator('body').inner_text(timeout=2500)):break
                attempted+=1
                pages_before=list(page.context.pages)
                candidate.first.click(timeout=2500,no_wait_after=True)
                try:page.wait_for_url(lambda u: bool(allowed(str(u),source) and re.search(source['detail_pattern'],str(u),re.I)),timeout=3000)
                except Exception:pass
                new_pages=[p for p in page.context.pages if p not in pages_before]
                destinations=[page.url]
                for popup in new_pages:
                    try:popup.wait_for_load_state('domcontentloaded',timeout=3500);destinations.append(popup.url)
                    except Exception:pass
                    finally:popup.close()
                for dest in destinations:
                    if dest==before:continue
                    job=observed_navigation_job(title,dest,base,source)
                    if job:out[job['id']]=job
                # Stop if navigation leaves the public source or encounters a challenge.
                if not allowed(page.url,source):break
                if block_reason(None,page.locator('body').inner_text(timeout=2500)):break
            except Exception:continue
        return list(out.values()),attempted

    def render(self,url,accept=None,source=None):
        if not self.browser: return {'url':url,'html':'','status':None,'method':'js','error':'browser_disabled'}
        page=None
        try:
            if not self.chromium:
                from playwright.sync_api import sync_playwright
                self.pw=sync_playwright().start();self.chromium=self.pw.chromium.launch(headless=True)
            page=self.chromium.new_page(); responses=[]; found={}
            def observe(req):
                # Observe completed first-party responses delivered by normal, anonymous
                # navigation. A browser-generated CSRF query is not replayed or stored.
                # Detail links still undergo allowed() and public_url() independently.
                if not source or len(responses)>=50 or req.resource_type not in ('xhr','fetch'):return
                try:
                    r=req.response()
                    if r and same_source_origin(r.url,source) and r.status==200 and 'json' in r.headers.get('content-type','').lower():
                        responses.append(r)
                except Exception:pass
            page.on('requestfinished',observe)
            response=page.goto(url,wait_until='domcontentloaded',timeout=20000)
            status=response.status if response else None
            end=time.monotonic()+12
            processed=0
            while True:
                text=page.locator('body').inner_text(timeout=3000)
                error=block_reason(status,text)
                if not error and source and allowed(page.url,source):
                    while processed<len(responses):
                        r=responses[processed];processed+=1
                        try:
                            if int(r.headers.get('content-length','0') or 0)>2000000:continue
                            body=r.body()
                            if len(body)>2000000:continue
                            for j in json_job_links(json.loads(body),page.url,source):found[j['id']]=j
                        except Exception:pass
                result={'url':page.url,'html':page.content(),'status':status,'method':'js','error':error,'visible':text,'json_links':list(found.values()),'public_json_links':len(found),'public_json_responses':len(responses)}
                if error or time.monotonic()>=end or (accept and accept(result)):return result
                page.wait_for_timeout(500)
        except Exception as e: return {'url':url,'html':'','status':None,'method':'js','error':str(e).split('\n')[0][:160]}
        finally:
            if page: page.close()
    def fetch(self,url,accept,source=None):
        h=self.http(url)
        if h['error'] and (h['error'] in ('http_401','http_403','http_404','http_410','http_429','challenge_or_block')): return h, [h['method']+':'+h['error']]
        if not h['error'] and accept(h): return h,['http:accepted']
        if not self.browser: return h,['http:'+str(h['error'] or 'insufficient_content'),'js:disabled']
        j=self.render(url,accept,source)
        # Preserve observed HTTP evidence if the browser fallback itself failed.
        if j['error'] and not h['error'] and source and allowed(h['url'],source) and extract_result(h,source):
            return h,['http:partial_content','js:'+str(j['error'])]
        return j,['http:'+str(h['error'] or 'insufficient_content'),'js:'+str(j['error'] or ('accepted' if accept(j) else 'insufficient_content'))]

def collect_source(source,browser=True):
    f=Fetcher(browser); records={}; audit=[]; pages=0; pagination_unverified=True
    try:
        queue=list(source['urls']); visited=set(); fingerprints=set(); limit=source.get('max_pages',4)+len(queue)-1; deadline=time.monotonic()+120
        while queue and pages<limit and time.monotonic()<deadline:
            url=queue.pop(0)
            if url in visited: continue
            visited.add(url); pages+=1
            def accept(x):
                if not allowed(x['url'],source):return False
                return bool((fp:=page_fingerprint(extract_result(x,source))) and fp not in fingerprints)
            result,attempts=f.fetch(url,accept,source)
            found=extract_result(result,source) if not result['error'] and allowed(result['url'],source) else []
            fp=page_fingerprint(found)
            repeated=bool(fp and fp in fingerprints)
            if fp:fingerprints.add(fp)
            added=sum(j['id'] not in records for j in found)
            for j in found: records.setdefault(j['id'],j)
            # Do not follow pagination from a page that only repeats the last set.
            nxt=next_links(result['html'],result['url'],source) if found and not repeated else []
            if source.get('association') and found:
                # The official board's page query parameter is documented by visible pagination links.
                # Continue only if it was observed or the next page link is already present.
                nxt=sorted(nxt,key=lambda u:int(dict(parse_qsl(urlsplit(u).query)).get('page','999')) if dict(parse_qsl(urlsplit(u).query)).get('page','999').isdigit() else 999)
            if repeated and not added:
                # Keep independent configured entry points, discard repeated pagination chain.
                queue=[v for v in queue if v in source['urls']]
            queue += [v for v in nxt if v not in visited and v not in queue]
            audit.append({'url':url,'final_url':result['url'] if allowed(result['url'],source) else None,'attempts':attempts,'items':len(found),'new_unique':added,'repeated_page':repeated,'public_json_links':result.get('public_json_links',0),'public_json_responses':result.get('public_json_responses',0),'diagnostics':diagnostic_counts(result['html'],result['url'],source) if not result['error'] and allowed(result['url'],source) else {},'list_fingerprint':fp,'error':result['error'] or ('repeated_page_no_progress' if repeated else 'no_identifiable_job_links' if not found else None)})
            time.sleep(.5)
        # No count/absence guarantee: link-based page traversal can miss JS-only pagination or titles.
        return list(records.values()), {'source':source['id'],'name':source['name'],'group':source['group'],'pages_attempted':pages,'identified':len(records),'related':sum(j['related'] for j in records.values()),'status':'partial_list' if records else 'not_collected','pagination_exhaustive':False,'queue_remaining':len(queue),'attempts':audit,'minimum_pages_target':source.get('min_pages'),'minimum_pages_with_items_met':len({a['list_fingerprint'] for a in audit if a['items']>0})>=source.get('min_pages',1),'unique_pages':len(fingerprints),'repeated_pages':sum(a['repeated_page'] for a in audit)}
    finally: f.close()

def date_iso(s):
    m=DATE.search(s)
    if not m: return None
    try: return datetime(int(m[1]),int(m[2]),int(m[3]),tzinfo=KST).date().isoformat()
    except ValueError: return None

def stable_detail_hash(body):
    # Ignore presentation-only counter updates, never remove absolute dates or requirements.
    body=re.sub(r'(?<![A-Za-z0-9])D\s*[-+]\s*\d+\b','',body,flags=re.I)
    body=re.sub(r'(?:조회수|조회 수|스크랩 수)\s*[:：]?\s*[\d,]+','',body)
    return digest(clean(body))

def detail_metadata(result,job,source):
    html=result['html']; soup=parse_html(html); text=visible_text(parse_html(html)); out={'detail_status':'unverified','employment':'unknown','deadline':None,'deadline_time':None,'posted_date':None,'start_date':None,'workplace':None,'technologies':[], 'experience':None,'application':'unverified','review_needed':True,'detail_hash':None}
    if result['error'] or not allowed(result['url'],source): return out
    if job_key(source['id'],result['url'])!=job['id']: return out|{'detail_status':'identity_mismatch'}
    # Use JobPosting JSON-LD only if URL/identity is compatible with current detail. Never infer from footer.
    schemas=[]
    for script in soup.find_all('script',type='application/ld+json'):
        try:
            obj=json.loads(script.string or script.get_text())
            vals=obj if isinstance(obj,list) else obj.get('@graph',[obj]) if isinstance(obj,dict) else []
            schemas += [x for x in vals if isinstance(x,dict) and ('JobPosting' in ([x.get('@type')] if isinstance(x.get('@type'),str) else x.get('@type',[])))]
        except (ValueError,TypeError): pass
    # Normalize title matching; if the candidate came from a list, require it in a real heading or JobPosting title.
    norm=lambda s: re.sub(r'[^0-9a-z가-힣]','',s.lower())
    title=job['title']
    if source['id']=='kakao':title=re.split(r'\s*영입마감일\s*|\s*회사정보\s*|\s*직원유형\s*',title,maxsplit=1)[0]
    if source['id'] in ('shinhanbank','shinhands','hanati'):
        title=re.sub(r'^(?:진행|마감|접수중)\s+20\d{2}[./-]\d{1,2}[./-]\d{1,2}\s*~\s*20\d{2}[./-]\d{1,2}[./-]\d{1,2}\s*','',title)
    target=norm(title)
    headings=[clean(h.get_text(' ',strip=True)) for h in soup.select('h1,h2,h3,h4')]
    def matches(s):
        n=norm(s)
        return bool(n and target and len(target)>=5 and (target==n or (len(target)>=10 and target in n) or (len(n)>=10 and n in target)))
    schema=next((x for x in schemas if matches(str(x.get('title',''))) and (not x.get('url') or job_key(source['id'],urljoin(result['url'],str(x['url'])))==job['id'])),None)
    if not (schema or any(matches(h) for h in headings)): return out|{'detail_status':'identity_unproven'}
    # Visible DOM text can still include hidden/common menu text; do not assert live apply button here.
    scope=next((h.find_parent('article') or h.find_parent('main') for h in soup.select('h1,h2,h3,h4') if matches(h.get_text(' ',strip=True)) and (h.find_parent('article') or h.find_parent('main'))),None)
    body=clean(scope.get_text(' ',strip=True)) if scope else ''
    if schema: body=clean(BeautifulSoup(str(schema.get('description','')),'html.parser').get_text(' ',strip=True)) or body
    if not body:
        # Some hiring vendors lack semantic main/article. Accept a bounded heading
        # ancestor only if it contains job-specific responsibility and qualification sections.
        for h in soup.select('h1,h2,h3,h4'):
            if not matches(h.get_text(' ',strip=True)):continue
            for parent in list(h.parents)[:6]:
                if parent.name in ('body','html','[document]'):break
                candidate=clean(parent.get_text(' ',strip=True))
                if 80<=len(candidate)<=28000 and re.search(r'업무\s*(?:내용|소개)|주요\s*업무|직무\s*소개|합류하면\s*함께\s*할\s*업무|responsibilit',candidate,re.I) and re.search(r'지원\s*자격|자격\s*요건|필수\s*조건|이런\s*분과\s*함께하고\s*싶어요|qualifications?|requirements?',candidate,re.I):
                    body=candidate;break
            if body:break
    if len(body)<80: return out|{'detail_status':'detail_scope_unproven'}
    employment='unknown'
    e=str(schema.get('employmentType','')) if schema else ''
    # Generic interview-process boilerplate is not the job's employment type.
    employment_body=re.split(r'전형\s*(?:절차|단계|안내)|채용\s*(?:프로세스|절차)|유의\s*[/·]?\s*참고\s*사항|application process',body,maxsplit=1,flags=re.I)[0]
    if re.search(r'계약직|기간제|정규직\s*전환|시용.{0,30}평가|\b(?:CONTRACTOR|TEMPORARY|INTERN)\b',e+' '+employment_body,re.I): employment='nonpermanent_or_mixed'
    elif re.search(r'정규직|(?:고용형태|직원유형|근로조건)\s*[:：]?\s*정규',employment_body): employment='permanent_text'
    elif 'FULL_TIME' in e: employment='full_time_only_not_permanent_proof'
    start=deadline=posted=deadline_time=None
    if schema:
        posted=date_iso(str(schema.get('datePosted','')));deadline=date_iso(str(schema.get('validThrough','')))
        raw_deadline=str(schema.get('validThrough',''))
        if 'T' in raw_deadline:
            try:
                dt=datetime.fromisoformat(raw_deadline.replace('Z','+00:00'))
                if dt.tzinfo: dt=dt.astimezone(KST); deadline=dt.date().isoformat();deadline_time=dt.strftime('%H:%M KST')
            except ValueError:pass
    m=DATE_RANGE.search(body)
    if m:
        start=date_iso(m[1]);deadline=deadline or date_iso(m[2])
        tm=re.search(r'(\d{1,2}:\d{2})',m[2]);deadline_time=deadline_time or (tm[1] if tm else None)
    tech=[t for t in ['Java','Kotlin','Spring','Kafka','AWS','EKS','Kubernetes','MSA','DDD','Redis','SQL','Terraform','Prometheus','Grafana'] if re.search(r'(?<!\w)'+re.escape(t)+r'(?!\w)',body,re.I)]
    exp=re.search(r'(?:경력|유관경력|관련경력)\s*(?:약\s*)?\d+\s*(?:~\s*\d+\s*)?년\s*(?:이상|이하|내외)?',body)
    location=None; country=None
    if schema:
        loc=schema.get('jobLocation');loc=loc[0] if isinstance(loc,list) and loc else loc
        if isinstance(loc,dict):
            addr=loc.get('address',{});location=clean(' '.join(str(addr.get(k,'')) for k in ('addressCountry','addressRegion','addressLocality','streetAddress'))) if isinstance(addr,dict) else clean(str(addr))
            if isinstance(addr,dict):
                country=addr.get('addressCountry')
                if isinstance(country,dict):country=country.get('name') or country.get('@id')
    if not location:
        mloc=re.search(r'(?:근무지|근무지역|근무장소)\s*[:：]?\s*([^|]{2,90}?)(?=\s+(?:고용형태|모집기간|지원자격|자격요건|경력|주요업무|업무내용|전형절차|채용 시)|$)',employment_body)
        if mloc:location=clean(mloc[1])
    geo='unknown'
    if isinstance(country,str) and country.strip():
        geo='korea' if country.strip().upper() in {'KR','KOR','KOREA','SOUTH KOREA','REPUBLIC OF KOREA','대한민국','한국'} else 'outside_korea'
    elif location and re.search(r'대한민국|서울|경기|판교|성남|여의도|광화문|상암|South Korea|Seoul|Pangyo',location,re.I):geo='korea'
    elif location and re.search(r'\b(?:USA|Seattle|Singapore|Taiwan|Tokyo|Shanghai|Beijing|India|China|United States|Japan)\b',location,re.I):geo='outside_korea'
    out.update(workplace_country=country,geography=geo)
    out.update(detail_status='matched_detail_review',employment=employment,deadline=deadline,deadline_time=deadline_time,posted_date=posted,start_date=start,workplace=location or None,technologies=tech,experience=exp[0] if exp else None,detail_hash=stable_detail_hash(body),detail_hash_version=2)
    if deadline and deadline<now().date().isoformat(): out['application']='deadline_passed_extension_unverified'
    elif deadline and deadline==now().date().isoformat() and deadline_time:
        try:
            m=re.match(r'^(\d{1,2}):(\d{2})',deadline_time)
            if m and now().hour*60+now().minute>=int(m[1])*60+int(m[2]):
                out['application']='deadline_passed_extension_unverified'
        except (ValueError,TypeError):pass
    # Every machine extracted job stays review_needed; scope cannot prove active application control.
    return out

def verify_jobs(source,jobs,browser,cap):
    f=Fetcher(browser); out=[]
    try:
        deadline=time.monotonic()+90
        for j in jobs[:cap]:
            if time.monotonic()>deadline:break
            accept=lambda r: detail_metadata(r,j,source)['detail_status']=='matched_detail_review'
            result,attempts=f.fetch(j['url'],accept,source)
            meta=detail_metadata(result,j,source)
            out.append(j|meta|{'detail_attempts':attempts,'detail_checked_at':iso(),'final_url':result['url'] if allowed(result['url'],source) else None});time.sleep(.4)
        return out
    finally: f.close()

def previous_geography(j):
    return j.get('geography') or (j.get('previous_verified') or {}).get('geography')

def carry_watchlist(old, by_id, sources, today):
    """Recheck older related jobs even when missing from an incomplete listing."""
    cutoff=(today-timedelta(days=7)).isoformat()
    for key,prev in old.get('jobs',{}).items():
        if key in by_id or not prev.get('related') or prev.get('source') not in sources or previous_geography(prev)=='outside_korea':
            continue
        source=sources[prev['source']]
        if not allowed(prev.get('url',''),source):
            continue
        deadline=prev.get('deadline') or (prev.get('previous_verified') or {}).get('deadline')
        if deadline and deadline<cutoff:
            continue
        j={k:prev[k] for k in ('id','source','group','source_name','title','url','related') if k in prev}
        by_id[key]=j|{'listed':False,'discovery':'history_recheck'}
    return by_id

def prioritize_jobs(jobs, old):
    """Alternate new and historical jobs; rotate old jobs by last attempted time."""
    known=old.get('jobs',{})
    fresh=sorted((j for j in jobs if j['id'] not in known),key=lambda j:(not j['listed'],j['title']))
    existing=sorted((j for j in jobs if j['id'] in known),key=lambda j:(known[j['id']].get('last_detail_attempt_at') or known[j['id']].get('detail_checked_at') or '',not j['listed'],j['title']))
    result=[]
    for i in range(max(len(fresh),len(existing))):
        if i<len(fresh):result.append(fresh[i])
        if i<len(existing):result.append(existing[i])
    return result

def merge_state(old,current,stamp):
    records=dict(old.get('jobs',{})); changes=[]
    for j in current:
        key=j['id']; prev=records.get(key); n=dict(j)
        n['first_seen']=prev['first_seen'] if prev else stamp
        n['last_seen']=stamp if j.get('listed') else (prev or {}).get('last_seen')
        n['last_detail_attempt_at']=j.get('detail_checked_at') or (prev or {}).get('last_detail_attempt_at') or (prev or {}).get('detail_checked_at')
        n['last_observed_at']=stamp if j.get('listed') or j.get('detail_status')=='matched_detail_review' else (prev or {}).get('last_observed_at') or (prev or {}).get('last_seen')
        n['last_record_update_at']=stamp
        if prev and j.get('detail_status')!='matched_detail_review' and prev.get('detail_status')=='matched_detail_review':
            # Retain historical evidence separately, never mistake it for current proof.
            n['previous_verified']={k:prev.get(k) for k in ('detail_checked_at','employment','deadline','deadline_time','technologies','workplace','workplace_country','geography','experience','posted_date','detail_hash','detail_hash_version')}
        elif prev and prev.get('previous_verified') and j.get('detail_status')!='matched_detail_review':
            n['previous_verified']=prev['previous_verified']
        if prev is None: event='first_discovered' if j.get('listed') else 'web_first_checked' if j.get('discovery')=='web_discovery' else 'seed_first_checked'
        elif j.get('detail_hash') and (prev.get('detail_hash') or (prev.get('previous_verified') or {}).get('detail_hash')) and j.get('detail_hash_version')==(prev.get('detail_hash_version') if prev.get('detail_hash') else (prev.get('previous_verified') or {}).get('detail_hash_version')) and j['detail_hash']!=(prev.get('detail_hash') or (prev.get('previous_verified') or {}).get('detail_hash')): event='detail_changed_review'
        elif j.get('detail_status')=='matched_detail_review' and prev.get('detail_status')!='matched_detail_review': event='detail_recovered'
        elif j.get('listed') and not prev.get('last_seen'): event='first_list_discovery'
        else: event=None
        if event: changes.append({'event':event,'id':key,'title':n['title'],'url':n['url'],'observed_at':stamp})
        if prev and j.get('listed') and not prev.get('last_seen') and event!='first_list_discovery':
            changes.append({'event':'first_list_discovery','id':key,'title':n['title'],'url':n['url'],'observed_at':stamp})
        records[key]=n
    # No destructive deletions or closure inference if a source fails or list is partial.
    return {'jobs':records,'updated_at':stamp},changes

def atomic_json(path,obj):
    path.parent.mkdir(parents=True,exist_ok=True);tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding='utf-8');tmp.replace(path)

def run(args):
    cfg=json.loads(Path(args.config).read_text());sources=cfg['sources'];stamp=iso();outdir=Path(args.output);outdir.mkdir(parents=True,exist_ok=True)
    statefile=outdir/'state.json';old=json.loads(statefile.read_text()) if statefile.exists() else {'jobs':{}}
    alljobs=[];audits=[]
    def collect(s):
        try:return collect_source(s,not args.no_browser)
        except Exception as e:return [],{'source':s['id'],'name':s['name'],'group':s['group'],'status':'failed','error':str(e)[:200],'identified':0,'related':0,'pagination_exhaustive':False}
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        for records,audit in pool.map(collect,sources):alljobs+=records;audits.append(audit)
    # Exact known links are independent checks, never labelled newly posted or listed unless actually seen.
    by_id={j['id']:j for j in alljobs};sm={s['id']:s for s in sources}
    for seed in cfg.get('seed_details',[]):
        s=sm[seed['source']];key=job_key(s['id'],seed['url']);by_id.setdefault(key,{'id':key,'source':s['id'],'group':s['group'],'source_name':s['name'],'title':seed['title'],'url':seed['url'],'related':True,'listed':False,'discovery':'seed'})
    # Supplemental official links found by the reporting/search pass. Do not trust
    # metadata as live proof; only fetch URLs covered by an existing public source.
    supplemental=[]
    supplement_file=outdir/'web_discoveries.json'
    if supplement_file.exists():
        try:
            supplement=json.loads(supplement_file.read_text())
            supplemental=[x for x in supplement.get('jobs',{}).values() if isinstance(x,dict) and isinstance(x.get('url'),str) and isinstance(x.get('title'),str)]
        except (ValueError,TypeError,AttributeError) as e:
            print('Supplemental index unreadable:',type(e).__name__)
    unmatched=[]
    for entry in supplemental:
        u=entry['url']
        s=next((s for s in sources if allowed(u,s) and re.search(s['detail_pattern'],u,re.I)),None)
        if not s:
            unmatched.append({'title':entry['title'],'url':u,'company':entry.get('company'),'last_checked_at':entry.get('last_checked_at'),'status':'web_review_only'})
            continue
        deadline=entry.get('deadline')
        if isinstance(deadline,str) and re.fullmatch(r'20\d{2}-\d{2}-\d{2}',deadline) and deadline<(now().date()-timedelta(days=7)).isoformat():
            continue
        key=job_key(s['id'],u)
        by_id.setdefault(key,{'id':key,'source':s['id'],'group':s['group'],'source_name':s['name'],'title':entry['title'],'url':u,'related':True,'listed':False,'discovery':'web_discovery'})
    carry_watchlist(old,by_id,sm,now().date())
    alljobs=list(by_id.values());by_source={s['id']:[] for s in sources}
    for j in alljobs:
        if j['related']:by_source[j['source']].append(j)
    for sid,jobs in by_source.items():by_source[sid]=prioritize_jobs(jobs,old)
    def check(s):
        try:return verify_jobs(s,by_source[s['id']],not args.no_browser,args.detail_cap)
        except Exception:return []
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        checked=[j for batch in pool.map(check,sources) for j in batch]
    for j in checked: by_id[j['id']]=j
    # Record a capped/unattempted detail distinctly.
    current=list(by_id.values()); checked_ids={j['id'] for j in checked}
    for j in current:
        if j['id'] not in checked_ids:j['detail_status']='not_attempted'
    state,changes=merge_state(old,current,stamp);atomic_json(statefile,state)
    report={'generated_at':iso(),'started_at':stamp,'mode':args.mode,'source_count':len(sources),'list_sources_with_items':sum(a.get('identified',0)>0 for a in audits),'list_coverage_proven':False,'overall_recall':None,'unconfigured':cfg.get('unconfigured',[]),'audits':audits,'changes':changes,'candidates':[state['jobs'][j['id']] for j in current if j['related']],'baseline':not bool(old.get('jobs')),'verification_policy':'All candidates require human/AI official detail and current application review; no automated confirmed-active assertions.'}
    # Full cumulative state is separate from this run; stale records are never proof of active hiring.
    report['run_id']=os.environ.get('GITHUB_RUN_ID')
    report['code_sha']=os.environ.get('GITHUB_SHA')
    report['supplemental_web_count']=len(supplemental)
    report['web_review_only']=unmatched
    report['stored_job_count']=len(state['jobs'])
    report['stored_related_count']=sum(bool(j.get('related')) for j in state['jobs'].values())
    report['history_recheck_count']=sum(j.get('discovery')=='history_recheck' and j.get('detail_checked_at') is not None for j in current)
    report['existing_detail_recheck_count']=sum(j['id'] in old.get('jobs',{}) for j in checked)
    report['new_detail_check_count']=sum(j['id'] not in old.get('jobs',{}) for j in checked)
    report['detail_attempt_count']=len(checked)
    report['detail_matched_count']=sum(j.get('detail_status')=='matched_detail_review' for j in checked)
    report['excluded_outside_korea']=[{'id':j['id'],'title':j['title'],'url':j['url'],'workplace':j.get('workplace') or (j.get('previous_verified') or {}).get('workplace')} for j in report['candidates'] if previous_geography(j)=='outside_korea']
    report['candidates']=[j for j in report['candidates'] if previous_geography(j)!='outside_korea']
    report['collection_status']='partial' if report['list_sources_with_items'] else 'no_lists_collected'
    report['source_link_coverage']=round(report['list_sources_with_items']/len(sources),4) if sources else None
    report['detail_match_rate']=round(report['detail_matched_count']/report['detail_attempt_count'],4) if report['detail_attempt_count'] else None
    report['watchlist']=[{'id':j['id'],'title':j['title'],'url':j['url'],'source':j['source'],'first_seen':j.get('first_seen'),'last_seen':j.get('last_seen'),'last_detail_attempt_at':j.get('last_detail_attempt_at') or j.get('detail_checked_at'),'status':'not_observed_this_run'} for j in state['jobs'].values() if j.get('related') and j['id'] not in by_id]
    atomic_json(outdir/'latest.json',report)
    # Small, structured reporting index; full records and evidence remain in latest/state.
    fields=('id','source','source_name','group','title','url','listed','discovery','first_seen','last_seen','detail_status','employment','deadline','deadline_time','posted_date','workplace','geography','experience','technologies','application','last_detail_attempt_at','detail_checked_at','previous_verified')
    index={k:report[k] for k in ('generated_at','started_at','mode','run_id','code_sha','collection_status','source_count','list_sources_with_items','source_link_coverage','detail_attempt_count','detail_matched_count','detail_match_rate','overall_recall','stored_job_count','stored_related_count','supplemental_web_count','history_recheck_count','unconfigured','baseline','changes','watchlist','web_review_only','excluded_outside_korea')}
    index['audits']=[{k:a.get(k) for k in ('source','name','group','identified','related','status','unique_pages','repeated_pages','minimum_pages_with_items_met')}|{'errors':list(dict.fromkeys(([a['error']] if a.get('error') else [])+[x.get('error') for x in a.get('attempts',[]) if x.get('error')]))} for a in audits]
    index['candidates']=[{k:j[k] for k in fields if k in j and j[k] is not None} for j in report['candidates']]
    # Keep scheduled windows separate from manual runs. Persist recent event history
    # so repeated executions between reports do not erase earlier discoveries.
    index['existing_detail_recheck_count']=report['existing_detail_recheck_count']
    index['new_detail_check_count']=report['new_detail_check_count']
    events_path=outdir/'recent_events.json'
    prior_events=[]
    if events_path.exists():
        try: prior_events=json.loads(events_path.read_text()).get('events',[])
        except (ValueError,TypeError,AttributeError):pass
    else:
        # Bootstrap the new index from retained snapshots, not from current-list guesses.
        for path in sorted((outdir/'history').glob('*/*.json'))[-30:]:
            try:
                old_report=json.loads(path.read_text())
                for event in old_report.get('changes',[]):
                    prior_events.append(event|{'observed_at':event.get('observed_at') or old_report.get('started_at')})
            except (ValueError,TypeError,AttributeError,OSError):pass
    cutoff=(now()-timedelta(days=7)).isoformat(timespec='seconds')
    events={}
    for e in prior_events+changes:
        if not isinstance(e,dict) or not isinstance(e.get('observed_at'),str) or e['observed_at']<cutoff:continue
        events[(e.get('id'),e.get('event'),e['observed_at'])]=e
    recent=sorted(events.values(),key=lambda e:e['observed_at'])
    atomic_json(events_path,{'generated_at':report['generated_at'],'window_days':7,'events':recent})
    atomic_json(outdir/'report_index.json',index)
    if args.mode in ('morning','evening'):
        atomic_json(outdir/('report_'+args.mode+'.json'),index)
    # Per-run immutable audit history; keep only public metadata and explicit uncertainty.
    history_path=outdir/'history'/now().strftime('%Y-%m-%d')/(now().strftime('%H%M%S%f')+'_'+args.mode+'.json')
    atomic_json(history_path,report)
    lines=[f"# 채용 수집 스냅샷 — {report['generated_at']}",f"- 소스: {report['list_sources_with_items']}/{len(sources)}에서 개별 링크 발견 (목록 전수 확인율 아님)",f"- 기준선 첫 실행: {report['baseline']}",f"- 누적 {report['stored_job_count']}건 / 기술 관련 {report['stored_related_count']}건 / 기존 목록 미노출 재확인 {report['history_recheck_count']}건",'- 전체 공고 발견율: 측정 불가 / 모든 후보는 공식 재검증 필요','', '## 신규 발견 및 변경 후보']
    index={c['id']:c for c in report['candidates']}
    for e in changes:
        if e['id'] in index:lines.append(f"- {e['event']} | [{e['title']}]({e['url']})")
    lines+=['','## 전체 관련 후보 (현재 실행에서 관찰)']
    for j in report['candidates']:lines.append(f"- [{j['title']}]({j['url']}) | {j['source_name']} | {j.get('detail_status')} | {j.get('employment','unknown')} | 마감 {j.get('deadline') or '미확인'}")
    lines+=['','## 정보원 실패/확인 상태']+[f"- {a['name']}: {a['status']} / {a.get('identified',0)}건" for a in audits]+['','## 별도 공식 소스 미구성']+['- '+x for x in report['unconfigured']]
    (outdir/'latest.md').write_text('\n'.join(lines)+'\n',encoding='utf-8');print('\n'.join(lines[:12]))
    # Fail CI visibly if no source yielded records, but persist audit output before caller exits.
    return 2 if not report['list_sources_with_items'] else 0

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--config',default=str(ROOT/'sources.json'));p.add_argument('--output',default=str(ROOT/'data'));p.add_argument('--mode',choices=['morning','evening','manual'],default='manual');p.add_argument('--workers',type=int,default=4);p.add_argument('--detail-cap',type=int,default=6);p.add_argument('--no-browser',action='store_true');sys.exit(run(p.parse_args()))
