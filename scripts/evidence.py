"""Trusted sources and reproducible field checks. No discovery result grants approval."""
import hashlib
import html
import ipaddress
import json
import re
import socket
import subprocess
import urllib.request
from urllib.parse import urlsplit

MEDICAL = frozenset("""
www.nmpa.gov.cn english.nmpa.gov.cn datasearch.nmpa.gov.cn www.cde.org.cn
wbca.cde.org.cn www.nhsa.gov.cn www.fda.gov api.fda.gov www.accessdata.fda.gov
dailymed.nlm.nih.gov www.pmda.go.jp www.ema.europa.eu
""".split())
SUPPLIERS = frozenset("""
pim.mitutoyo.com www.mi.com www.hakko.com www.tp-link.com www.osha.gov www.bosch-professional.com
www.fluke.com next.henkel-adhesives.com www.henkel-adhesives.com www.3m.com
www.knipex.com www.blum.com www.michelinman.com www.zwilling.com www.staedtler.com
www.petzl.com www.kaercher.com www.mitutoyo.com www.sandvik.coromant.com
www.nortonabrasives.com www.dji.com www.ifixit.com www.uni-trend.com www.worx.com
""".split())
DISCOVERY = MEDICAL | SUPPLIERS | {'cima.aemps.es','www.chugai-pharm.co.jp','www.gilead.com','www.ndf.gov.sg','www.ilyang.co.kr','pharm.ncmi.cn',
                                     'www.kegg.jp','dailymed-beta.nlm.nih.gov'}

def require(condition, message):
    if not condition:
        raise ValueError(message)

def host(url, allowed=DISCOVERY):
    u=urlsplit(url)
    require(u.scheme=='https' and u.netloc in allowed and not u.fragment and
            not re.search(r'[\s\\\x00-\x1f]',url), 'untrusted URL')
    return u.netloc

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args):
        return None

def download(url,allowed=DISCOVERY):
    domain=host(url,allowed)
    addresses=socket.getaddrinfo(domain,443,type=socket.SOCK_STREAM)
    require(addresses and all(ipaddress.ip_address(a[4][0]).is_global for a in addresses),
            'non-public destination')
    with urllib.request.build_opener(NoRedirect).open(url,timeout=25) as response:
        require(response.url==url and response.status==200,'unexpected response')
        body=response.read(20_000_001)
        require(500<=len(body)<=20_000_000,'unexpected size')
        return body

def sha(data):
    return hashlib.sha256(data).hexdigest()

def compact(s):
    return re.sub(r'\s+','',s)

def cn_fields(body,code):
    require(body.startswith(b'%PDF-'),'expected PDF')
    raw=subprocess.run(['pdftotext','-f','1','-l','4','-layout','-','-'],input=body,
                       capture_output=True,timeout=12,check=True).stdout.decode()
    require('编码：'+code in compact(raw[:500]),'different application')
    s=raw.split('药品通用名称（中文、含剂型）',1)[1]
    name,brand=map(str.strip,s.splitlines()[0].split('商品名'))
    holder=re.search(r'上市许可持有人（授权企业） *(.+)',s)[1].strip()
    reg=compact(re.search(r'药品注册分类 *(.+)',s)[1])
    number_block=compact(s.split('注册证号/批准文号',1)[1])
    seq=re.match(r'(?:国药准字[HSZ]J?\d{8}[、，,；;\/]?)+',number_block)
    require(seq,'missing registration field')
    numbers=re.findall(r'[HSZ]J?\d{8}',seq[0])
    indication=compact(s.split('说明书全部适应症/功能主治',1)[1].split('说明书用法用量',1)[0])
    require(0<len(indication)<3500 and len(holder)<150,'unexpected field layout')
    return dict(name=name,brand='' if brand=='无' else brand,holder=holder,
                registration=reg,numbers=numbers,indication=indication)

def span_values(body):
    return [html.unescape(re.sub('<[^>]+>','',t)).strip()
            for t in re.findall('<span[^>]*>(.*?)</span>',body.decode(),re.S) if t.strip()]

from functools import lru_cache

@lru_cache(maxsize=1)
def ema_rows(body):
    # Cache only identical bytes within this process. Keep every duplicate for ambiguity checks.
    import openpyxl,io
    entries={}
    rows=openpyxl.load_workbook(io.BytesIO(body),read_only=True).active.values
    for row in rows:
        if row[0]=='Human':
            entries.setdefault(row[2],[]).append(row)
    return entries

def extract(url,body,spec):
    typ=spec['kind']
    if typ in ("ema_smpc","ema_biosimilar","mitutoyo_row"):
        from intake import extract_review
        return extract_review(url,body,spec)
    if typ=='nhsa_application':
        require(host(url)=='www.nhsa.gov.cn','wrong jurisdiction')
        code=spec['code']
        require(url.endswith('/'+code+'/'+code+'.pdf'),'application URL mismatch')
        return cn_fields(body,code)
    if typ=='mi_spec':
        require(host(url)=='www.mi.com','wrong manufacturer')
        values=span_values(body)
        out={'product':values[0]}
        for label in spec['labels']:
            require(values.count(label)==1,'missing or ambiguous label')
            out[label]=values[values.index(label)+1]
        return out
    if typ=='ema_medicine':
        require(host(url)=='www.ema.europa.eu','wrong agency')
        rows=ema_rows(body).get(spec["number"],[])
        columns=(1,2,3,7,8,25,31)
        items=[dict(zip(('brand','number','status','active','area','listed_company','date'),
                        (r[i] for i in columns))) for r in rows if r[0]=='Human' and r[2]==spec['number']]
        require(len(items)==1,'unexpected EMA medicine')
        return items[0]
    if typ=='fda_ob':
        require(url=='https://www.fda.gov/media/76860/download','wrong FDA source')
        from sources import products
        entries=[r for r in products(body) if (r['Appl_No'],r['Product_No'])==
                 (spec['application'],spec['product'])]
        require(len(entries)==1,'FDA identity or RLD changed')
        return entries[0]
    if typ=='title':
        return {'model_spec':re.search(r'<title>(.*?)</title>',body.decode(),re.S)[1].strip()}
    if typ=='hakko':
        require(host(url)=='www.hakko.com','wrong maker')
        return {'model':re.search(r'<span itemprop="name">(.*?)</span>',body.decode())[1],
                'model_spec':next(x for x in re.findall(r'<li>([^<>]+)</li>',body.decode()) if x.startswith(spec['label']))}
    if typ=='text_block':
        text=compact(html.unescape(re.sub('<[^>]+>',' ',body.decode())))
        start,end=map(compact,spec['bounds'])
        require(text.count(start)==1 and end in text.split(start)[1],'ambiguous boundaries')
        return {'section':start+text.split(start)[1].split(end)[0]+end}
    raise ValueError('unsupported evidence format')

def fragments(values):
    return {field:sha(json.dumps(value,sort_keys=True,ensure_ascii=False).encode())
            for field,value in values.items()}

def check_snapshot(url,body,spec):
    if not spec.get('kind'):
        return sha(body)==spec['sha256']
    values=extract(url,body,spec)
    return values==spec['values'] and fragments(values)==spec['fragments']

def clinical_gate(row,e):
    """Restrict automated Chinese filings to exact transcriptions, not regulatory conclusions."""
    require(row['audit_status']=='cn_scope' and e['review']['kind']=='filing_only',
            'other clinical sources require a reviewed adapter')
    require(e['review']['category']==row['category'] and e['review']['form']==row['forms'],
            'unreviewed category/form')
    require(set(x['url'] for x in row['cn'])==set(e['proof']) and row['cn'],'source mismatch')
    for p in row['cn']:
        proof=e['proof'][p['url']]
        require(proof['kind']=='nhsa_application','invalid medical evidence')
        fields=proof['values']
        require(proof['fragments']==fragments(fields),'field evidence mismatch')
        require({k:v for k,v in fields.items() if k!='indication'}==
                {k:v for k,v in p.items() if k!='url'},'misattributed filing')
        require(p['name']==row['generic'] and e['review']['clinical_basis'][p['url']]==fields['indication'],
                'different medicine or indication')
    require(row.get('source_warning','') in ('','部分来源复查未能访问，请核对原件。'),'invalid warning')
    require(set(row)<=set('id generic forms category origin_brand origin_brand_en origin_company domestic_examples aliases note source_url verified_on audit_status cn cn_checked source_warning'.split()),'unsupported claim')
    require(not any(row.get(k) for k in ['origin_brand','origin_brand_en','origin_company','domestic_examples','aliases','note']),
            'filing cannot establish origin, marketing or generic equivalence')

def us_gate(row,e):
    from sources import FDA
    require(set(e['proof'])=={FDA} and e['proof'][FDA]['kind']=='fda_ob','expected Orange Book product')
    x=e['proof'][FDA]['values']
    require(x['RLD']=='Yes' and x['Appl_Type']=='N' and row['us_record']==x,'FDA record mismatch')
    require(row['origin_brand_en'].upper()==x['Trade_Name'] and row['forms']==[x['DF;Route'].split(';')[0]],'wrong brand/form')
    require(row['origin_company']=='美国申请人：'+x['Applicant_Full_Name'] and row['origin_brand']=='美国参比制剂','wrong role')
    require(not row['domestic_examples'] and row['note']==us_note(x),'unsupported clinical claim')
    require(row['generic']==x['Ingredient'].capitalize() and row['aliases']==[x['Appl_No']] and row['us_rld'] is True,'unverified alias')
    require(e['review']['category']==row['category'] and e['review']['clinical_basis'],'missing indication review')
    require(set(row)==set('id generic category aliases forms note us_record us_rld source_url origin_brand origin_brand_en origin_company domestic_examples audit_status verified_on audit_scope'.split()),'unsupported US claim')

def us_note(x):
    return ' · '.join([x['Ingredient'],x['DF;Route'],x['Strength'],'NDA '+x['Appl_No']])
