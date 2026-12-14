"""Only block confirmed collisions. Treat missing attributes as unknown."""
import re
import unicodedata
from collections import defaultdict


def norm(value):
    return re.sub(r'\s+', '', unicodedata.normalize('NFKC', str(value)).casefold())


def keys(r):
    us = r.get('us_record', {})
    if us:
        yield ('FDA', us['Appl_No'], us['Product_No'])
    for product in r.get('cn', []):
        for number in product['numbers']:
            yield ('CN', norm(number))
    fields = (r.get('ingredient') or us.get('Ingredient'), r.get('salt') or us.get('Ingredient'),
              sorted(r['forms']), r.get('route') or us.get('DF;Route'),
              r.get('strength') or us.get('Strength'))
    if all(fields):
        yield ('formulation', *map(norm, fields))


def scan(rows):
    seen = {}
    candidates = defaultdict(list)
    for r in rows:
        for key in keys(r):
            if key in seen:
                raise ValueError((r['id'],seen[key],key))
            seen[key] = r['id']
        names = [r['generic'],r.get('ingredient',''),r.get('us_record',{}).get('Ingredient','')]
        names += [p['name'] for p in r.get('cn',[])] + r.get('aliases',[])
        for value in sorted(set(map(norm,names))):
            core = re.sub(r'(口崩片|缓释片|肠溶片|片剂?|胶囊|注射液|软膏|滴眼液)$','',value)
            if len(core)>=3 and not core.isdigit() and r['id'] not in candidates[core]:
                candidates[core].append(r['id'])
    return {k:v for k,v in candidates.items() if len(v)>1}
