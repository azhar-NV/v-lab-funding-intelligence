import os, json, urllib.request, urllib.parse, re
from datetime import datetime, timezone
base=os.environ['SUPABASE_URL'].rstrip('/')+'/rest/v1/'
key=os.environ['SUPABASE_SECRET_KEY']
def api(path, data=None, prefer='return=representation'):
    req=urllib.request.Request(base+path, data=None if data is None else json.dumps(data).encode(),headers={'apikey':key,'Content-Type':'application/json','Prefer':prefer})
    with urllib.request.urlopen(req,timeout=60) as r:
        b=r.read(); return json.loads(b) if b else None
# UKRI official opportunity RSS feed. Entries are not assumed to be open or SME eligible.
import xml.etree.ElementTree as ET
url='https://www.ukri.org/opportunity/feed/'
with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'VLabFundingMonitor/1.0'}),timeout=60) as r: root=ET.fromstring(r.read())
items=[]
for item in root.findall('.//item'):
    title=item.findtext('title') or ''; link=item.findtext('link') or ''
    if not title or not link.startswith('https://'): continue
    desc=re.sub('<[^>]+>',' ',item.findtext('description') or '')
    items.append(dict(source='UKRI',external_id=link,title=title,official_url=link,description=desc,last_seen=datetime.now(timezone.utc).isoformat()))
if not items: raise RuntimeError('No UKRI RSS items returned; check source')
profiles=api('profiles?active=eq.true&select=*')
for item in items:
    row=api('funding_calls?on_conflict=source,external_id',item,'resolution=merge-duplicates,return=representation')[0]
    for p in profiles:
        hay=(item['title']+' '+item['description']).casefold()
        matched=[k for k in p['keywords'] if k.strip() and k.casefold() in hay]
        if matched or not p['keywords']:
            api('profile_matches?on_conflict=profile_id,call_id',dict(profile_id=p['id'],call_id=row['id'],matched_keywords=matched,relevance_score=len(matched)),'resolution=ignore-duplicates,return=minimal')
for p in profiles:
    api('search_runs',dict(profile_id=p['id'],completed_at=datetime.now(timezone.utc).isoformat(),status='Completed',calls_found=len(items),trigger_type=os.getenv('GITHUB_EVENT_NAME','Manual')))
print(f'Processed {len(items)} UKRI entries')
