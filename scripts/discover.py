"""Discovery only. A title, link or matching string is never publication evidence."""
import concurrent.futures, io, re, subprocess
from urllib.parse import urljoin
from html.parser import HTMLParser
from identity import norm

NHSA='https://www.nhsa.gov.cn/art/2026/6/29/art_152_21132.html'
EMA='https://www.ema.europa.eu/en/documents/report/medicines-output-medicines-report_en.xlsx'
PMDA='https://www.pmda.go.jp/english/review-services/reviews/approved-information/drugs/0002.html'
feeds={'医保公示':NHSA,'NMPA':'https://www.nmpa.gov.cn/yaopin/ypggtg/index.html',
       'NMPA英文':'https://english.nmpa.gov.cn/drugs.html','CDE':'https://www.cde.org.cn/',
       'EMA':EMA,'PMDA':PMDA}
catalogs={
'胶粘密封':'https://www.3m.com/3M/en_US/p/c/tapes/',
'五金工具':'https://www.knipex.com/products',
'电子电工':'https://www.fluke.com/en-us/products/electrical-testing/digital-multimeters',
'家装五金':'https://www.blum.com/us/en/products/hingesystems/overview/',
'电动工具耗材':'https://www.bosch-professional.com/gb/en/accessories-171701-ocs-c/',
'汽车养护':'https://www.michelinman.com/auto/tires',
'厨房用品':'https://www.zwilling.com/us/knives/',
'文具办公':'https://www.staedtler.com/intl/en/products/pencils-and-accessories/',
'户外运动':'https://www.petzl.com/INT/en/Sport/Headlamps',
'清洁洗护':'https://www.kaercher.com/int/home-garden.html',
'网络设备':'https://www.tp-link.com/us/home-networking/wifi-router/',
'数码配件':'https://www.mi.com/global/product-list/smart-device/',
'劳保与安全防护':'https://www.3m.com/3M/en_US/p/c/ppe/',
'精密测量工具':'https://www.mitutoyo.com/products/',
'焊接工具':'https://www.hakko.com/english/products/',
'工业制造耗材':'https://www.3m.com/3M/en_US/p/c/abrasives/',
'CNC加工工具':'https://www.sandvik.coromant.com/en-us/tools',
'磨削与抛光耗材':'https://www.nortonabrasives.com/en-us/products',
'摄影器材及耗材':'https://www.dji.com/products/camera-drones',
'家庭维修工具':'https://www.ifixit.com/Tools',
'国产仪表':'https://www.uni-trend.com/',
'国产电动工具':'https://www.worx.com/power-tools.html'}

class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.items={}
        self.target=None
    def handle_starttag(self,tag,attrs):
        if tag=='a':self.target=dict(attrs).get('href')
    def handle_data(self,text):
        if self.target and text.strip():self.items[self.target]=text.strip()
    def handle_endtag(self,tag):
        if tag=='a':self.target=None

def discover(get,known):
    result={}
    def parse(pair):
        label,url=pair
        try:
            b=get(url)
            if not b:raise ValueError("unavailable")
            if label=="EMA":
                import openpyxl
                rows=openpyxl.load_workbook(io.BytesIO(b),read_only=True).active.values
                entries={r[2]:[r[1],r[7],r[8]] for r in rows if r[0]=='Human' and r[3]=='Authorised' and norm(r[1]) not in known}
            else:
                body=b.decode(errors='ignore')
                links=Links()
                links.feed(body)
                if label=='医保公示':
                    entries={k:[v.strip(),urljoin(url,u)] for k,v,u in re.findall(r'(YPS[WN]\d+)-([^：<]+)：<a href="([^"]+\.pdf)"',body) if norm(v) not in known}
                elif label=='PMDA':
                    pdf=urljoin(url,next(u for u in links.items if u.endswith('.pdf')))
                    text=subprocess.run(['pdftotext','-layout','-','-'],input=get(pdf),stdout=subprocess.PIPE,check=True).stdout.decode()
                    entries={pdf:[s.strip()[:190] for s in text.splitlines() if re.search(r'\bApproval\b',s) and re.search(r'\bmg\b',s)][:200]}
                else:
                    entries={urljoin(url,u):v[:150] for u,v in links.items.items() if not u.startswith(('#','javascript:')) and norm(v) not in known and re.search(r'药品|参比|一致性|批准|[A-Za-z]+[- ]?\d|[Dd]rug|[Aa]pprov|[Tt]ablet|[Cc]apsule|[Pp]roduct|[Tt]ools|[Ss]eries',v+' '+u)}
            result[label]={'source':url,'count':len(entries),'leads':entries}
        except Exception as exc:result[label]={'source':url,'error':type(exc).__name__}
    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        list(pool.map(parse,{**feeds,**catalogs}.items()))
    return result
