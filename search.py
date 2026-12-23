import os, json, urllib.request, urllib.parse, re, html, time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import xml.etree.ElementTree as ET
base=os.environ['SUPABASE_URL'].rstrip('/')+'/rest/v1/'
key=os.environ['SUPABASE_SECRET_KEY']
def now(): return datetime.now(timezone.utc).isoformat()
def fetch(url):
    with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'VLabFundingMonitor/2.0'}),timeout=35) as r: return r.read()
def api(path,data=None,prefer='return=representation'):
    req=urllib.request.Request(base+path,data=None if data is None else json.dumps(data).encode(),headers={'apikey':key,'Content-Type':'application/json','Prefer':prefer})
    with urllib.request.urlopen(req,timeout=60) as r:
        b=r.read(); return json.loads(b) if b else None
def clean(s): return re.sub(r'\s+',' ',html.unescape(re.sub(r'<[^>]+>',' ',s or ''))).strip()
def rss(url,source):
    root=ET.fromstring(fetch(url)); out=[]
    for i in root.findall('.//item'):
        title=clean(i.findtext('title')); link=i.findtext('link') or ''
        if title and link.startswith('https://'):
            out.append(dict(source=source,external_id=link,title=title,official_url=link,description=clean(i.findtext('description')),last_seen=now()))
    return out
def gov():
    q=urllib.parse.urlencode({'q':'innovation funding competition','count':100,'fields':'title,link,description'})
    data=json.loads(fetch('https://www.gov.uk/api/search.json?'+q)); out=[]
    for i in data.get('results',[]):
        link=i.get('link',''); title=i.get('title','')
        if link.startswith('/') and title:
            link='https://www.gov.uk'+link
            out.append(dict(source='GOV.UK',external_id=link,title=title,official_url=link,description=clean(i.get('description')),last_seen=now(),status='Potential lead'))
    return out
ALIASES={'xr':['extended reality','immersive technology','mixed reality','spatial computing'],'vr':['virtual reality'],'ar':['augmented reality'],'ai':['artificial intelligence','machine learning'],'sme':['small and medium enterprises','small businesses']}
def matches(item,keywords):
    hay=(item['title']+' '+item['description']).casefold()
    return [k for k in keywords if k.strip() and any(re.search(r'(?<!\w)'+re.escape(a.casefold())+r'(?!\w)',hay) for a in [k.strip()]+ALIASES.get(k.strip().casefold(),[]))]
def main():
    profiles=api('profiles?active=eq.true&select=*'); items={}; errors=[]; successful=0
    def collect(label,fn):
        nonlocal successful
        try:
            rows=fn(); successful+=1
            print(label,len(rows),flush=True)
            for row in rows: items[(row['source'],row['external_id'])]=row
        except Exception as e:
            errors.append(label+': '+str(e)); print(errors[-1],flush=True)
    collect('UKRI',lambda:rss('https://www.ukri.org/opportunity/feed/','UKRI'))
    collect('GOV.UK',gov)
    terms=sorted({k.strip() for p in profiles for k in p['keywords'] if k.strip()})[:30]
    for term in terms:
        phrase=ALIASES.get(term.casefold(),[term])[0]
        q=urllib.parse.urlencode({'q':f'"{phrase}" (grant OR funding OR competition) (UK OR Europe) when:30d','hl':'en-GB','gl':'GB','ceid':'GB:en'})
        def news(q=q):
            rows=rss('https://news.google.com/rss/search?'+q,'Google News')
            for row in rows:
                row['status']='Potential lead'; row['description']='Unverified news lead. Follow the news link to locate the official funding announcement. '+row['description']
            return rows
        collect('News '+term,news)
        time.sleep(.3)
    counts={p['id']:0 for p in profiles}
    for item in items.values():
        matched=[(p,matches(item,p['keywords'])) for p in profiles]
        matched=[(p,m) for p,m in matched if m or not p['keywords']]
        if not matched: continue
        row=api('funding_calls?on_conflict=source,external_id',item,'resolution=merge-duplicates,return=representation')[0]
        for p,m in matched:
            api('profile_matches?on_conflict=profile_id,call_id',dict(profile_id=p['id'],call_id=row['id'],matched_keywords=m,relevance_score=len(m)),'resolution=merge-duplicates,return=minimal')
            counts[p['id']]+=1
    for p in profiles:
        api('search_runs',dict(profile_id=p['id'],completed_at=now(),status='Completed' if not errors else ('Partial' if successful else 'Failed'),calls_found=counts[p['id']],trigger_type=os.getenv('GITHUB_EVENT_NAME','Manual'),error_message='; '.join(errors)[:4000] or None))
    if not successful: raise RuntimeError('All sources failed')
    print('Processed',len(items),'unique records')
if __name__=='__main__': main()
