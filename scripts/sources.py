from evidence import download,check_snapshot
import csv, json, io, zipfile, urllib.request, concurrent.futures, datetime, re
from pathlib import Path

FDA='https://www.fda.gov/media/76860/download'
def products(content):
    with zipfile.ZipFile(io.BytesIO(content)) as z:
        records=csv.DictReader(io.StringIO(z.read('products.txt').decode('latin1')),delimiter='~')
        return [r for r in records if r['RLD']=='Yes' and r['Appl_Type']=='N']

def get(url):
    try:
        return download(url)
    except Exception:
        return None

if __name__=='__main__':
    drugs=json.load(open('data/drug.json'))['drugs']
    tools=json.load(open('data/tools.json'))['items']
    urls={url for r in drugs+tools for url in [r.get('source_url'),r.get('second_url')] if url}
    urls.update(p['url'] for r in drugs for p in r.get('cn',[]))
    urls.update(r['category_url'] for r in drugs if r.get('category_url'))
    urls.update(r["pmda_url"] for r in drugs if r.get("pmda_url"))
    logs={page:json.load(open('audit/'+page+'.json')) for page in ('drug','tools')}
    urls.update(u for log in logs.values() for e in log.values() for u in e.get('proof',{}))
    import origin
    urls.update(u for group in origin.inputs()[2].values() for u in group)
    urls.add("https://www.tp-link.com/us/home-networking/wifi-router/")
    with concurrent.futures.ThreadPoolExecutor(6) as pool:
        pages=dict(zip(sorted(urls),pool.map(get,sorted(urls))))
    report={'checked':str(datetime.date.today()),'unavailable':[u for u,v in pages.items() if not v],
            'review':[], 'drug_candidates':[], 'tool_candidates':[]}
    try:
        rows=products(pages[FDA])
    except Exception:
        rows=[]
        report['review'].append('FDA download unavailable or invalid')
    current={r['origin_brand_en'].upper() for r in drugs}
    for r in drugs+tools:
        for url,terms in r.get('markers',{}).items():
            body=(pages.get(url) or b'').decode(errors='ignore').lower()
            if not all(t.lower() in body for t in terms):report['review'].append(r['id'])
        if r.get('us_record') and r['us_record'] not in rows:report['review'].append(r['id'])
    report['drug_candidates']=sorted({r['Trade_Name'] for r in rows if r['Type']=='RX' and r['Trade_Name'] not in current})
    known=json.dumps(tools).lower()
    for url,body in pages.items():
        if body and 'tp-link.com/' in url:
            report["tool_candidates"]=sorted(set(report["tool_candidates"]) | {m for m in re.findall(r'Archer [A-Z]+[0-9]+[A-Z]*',body.decode(errors='ignore')) if m.lower() not in known})
    import hashlib
    report['changed_evidence']=[]
    for page in ('drug','tools'):
        for k,e in logs[page].items():
            for url,snap in e.get('proof',{}).items():
                try:
                    good=check_snapshot(url,pages[url],snap)
                except Exception:
                    good=False
                if not good:report['changed_evidence'].append([k,url])
            for field,proof in e.get('field_evidence',{}).items():
                if proof['url'] in e.get('proof',{}):continue
                body=pages.get(proof['url'])
                if not body or hashlib.sha256(body).hexdigest()!=proof['sha256']:
                    report['changed_evidence'].append([k,field])
    # Never promote differences to a verification decision.
    report['review_queue']=[{'id':k,'field_or_source':f,'decision':'manual_review'} for k,f in report['changed_evidence']]
    from discover import discover,norm
    report['channels']=discover(get,{norm(x) for r in drugs+tools for x in [r.get('generic',''),r.get('origin_brand_en',''),r.get('item',''),*r['aliases']]})
    report['overdue']=[r['id'] for r in drugs+tools if not r.get('verified_on') or (datetime.date.today()-datetime.date.fromisoformat(r['verified_on'])).days>=90]
    from regulator import collect, submission_checks
    report['regulators'] = collect()
    report['submissions'] = submission_checks(logs, pages)
    from field_progress import progress
    report["field_progress"] = progress()
    report["origin_review"] = origin.review(pages)
    Path('source-check.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
    print(len(urls),len(report['unavailable']),report['review'],len(report['drug_candidates']),len(report['tool_candidates']))
