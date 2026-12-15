"""Cross-check exact English names only. Never infer formulation or origin."""
import json
from collections import defaultdict
from pathlib import Path
from evidence import ema_rows, sha
from sources import products, FDA

EMA = 'https://www.ema.europa.eu/en/documents/report/medicines-output-medicines-report_en.xlsx'


def compare(rows, fda, ema):
    index = defaultdict(list)
    for x in products(fda):
        index[x['Trade_Name'].casefold()].append(
            ['FDA', x['Ingredient'], x['Appl_No'], x['Product_No'],
             x['DF;Route'], x['Strength'], x['Type']])
    for number, entries in ema_rows(ema).items():
        for x in entries:
            if x[1] and x[7]:
                index[x[1].casefold()].append(['EMA', x[7], number, x[3]])
    results = {}
    for row in rows:
        names = {a.strip().casefold() for a in row['aliases'] if a.strip()}
        brand = row['origin_brand_en'].strip().casefold()
        candidates = index.get(brand, []) if brand else []
        matches = [x for x in candidates if x[1].strip().casefold() in names]
        results[row['id']] = dict(exact=matches, other=[x for x in candidates if x not in matches])
    return dict(sources={FDA: sha(fda), EMA: sha(ema)}, records=results)


if __name__ == '__main__':
    import sys
    rows = json.loads(Path('data/drug.json').read_text())['drugs']
    report = compare(rows, Path(sys.argv[1]).read_bytes(), Path(sys.argv[2]).read_bytes())
    print(json.dumps(report, ensure_ascii=False, indent=2))
