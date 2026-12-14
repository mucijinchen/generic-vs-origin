import csv, json, io, zipfile, urllib.request, concurrent.futures, datetime, re
from pathlib import Path

FDA='https://www.fda.gov/media/76860/download'
def products(content):
    with zipfile.ZipFile(io.BytesIO(content)) as z:
        records=csv.DictReader(io.StringIO(z.read('products.txt').decode('latin1')),delimiter='~')
        return [r for r in records if r['RLD']=='Yes' and r['Appl_Type']=='N']

def get(url):
    try:
        assert url.startswith('https://')
        with urllib.request.urlopen(url,timeout=20) as response:
            data=response.read(15000000)
        if len(data)<500: return None
        return data
    except Exception:
        return None

if __name__=='__main__':
    drugs=json.load(open('data/drug.json'))['drugs']
    tools=json.load(open('data/tools.json'))['items']
    urls={url for r in drugs+tools for url in [r.get('source_url'),r.get('second_url')] if url}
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
    report['drug_candidates']=sorted({r['Trade_Name'] for r in rows if r['Type']=='RX' and r['Trade_Name'] not in current and '2026' in r['Approval_Date']})
    known=json.dumps(tools).lower()
    for url,body in pages.items():
        if body and 'tp-link.com/' in url:
            report["tool_candidates"]=sorted(set(report["tool_candidates"]) | {m for m in re.findall(r'Archer [A-Z]+[0-9]+[A-Z]*',body.decode(errors='ignore')) if m.lower() not in known})
    Path('source-check.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
    print(len(urls),len(report['unavailable']),report['review'],len(report['drug_candidates']),len(report['tool_candidates']))
