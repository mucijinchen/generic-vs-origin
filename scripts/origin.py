"""Independent, conservative origin review. Preserve historical evidence."""
import datetime
import json
from pathlib import Path
from evidence import host, check_snapshot, sha
from sources import FDA, products
from identity import scan


def links(row, log):
    urls = set(log['urls']) | set(log.get('proof', {}))
    urls.update(p['url'] for p in row.get('cn', []))
    urls.update(v for k, v in row.items() if k.endswith('_url') and v)
    if row.get('us_record'):
        urls.add(FDA)
    for url in urls:
        host(url)
    return sorted(urls)


def inputs():
    rows = json.loads(Path('data/drug.json').read_text())['drugs']
    logs = json.loads(Path('audit/drug.json').read_text())
    urls = {r['id']: links(r, logs[r['id']]) for r in rows}
    for key, spec in epar_sources(logs).items():
        urls[key] = sorted(set(urls[key]) | {spec['url']})
    return rows, logs, urls


def epar_sources(logs):
    baseline = json.loads(Path('audit/origin.json').read_text())['records']
    sources = {}
    for key, record in baseline.items():
        if 'epar' in record and logs.get(key, {}).get('sha256') == record['sha256']:
            spec = record['epar']
            if host(spec['url']) != 'www.ema.europa.eu':
                raise ValueError(key)
            sources[key] = spec
    return sources


def review(pages):
    rows, logs, urls = inputs()
    try:
        us = products(pages[FDA])
    except Exception:
        us = []
    duplicates = scan(rows)
    sources = epar_sources(logs)
    from origin_names import compare, EMA
    names = {}
    if pages.get(FDA) and pages.get(EMA):
        try:
            names = compare(rows, pages[FDA], pages[EMA])
        except Exception as exc:
            names = {'error': type(exc).__name__}
    records = {}
    for row in rows:
        key = row['id']
        log = logs[key]
        matched, unresolved = [], []
        if key in sources:
            spec = sources[key]
            url = spec['url']
            html = (pages.get(url) or b'').decode(errors='replace').casefold()
            summary = row['eu_summary']
            ok = all(summary[k] and summary[k].casefold() in html
                     for k in ('number', 'brand', 'active'))
            (matched if ok else unresolved).append(url)
        for url, spec in log.get('proof', {}).items():
            if url == FDA and row.get('us_record') and spec.get('values') == row['us_record']:
                continue
            try:
                ok = check_snapshot(url, pages[url], spec)
            except Exception:
                ok = False
            (matched if ok else unresolved).append(url)
        if row.get('us_record'):
            (matched if row['us_record'] in us else unresolved).append(FDA)
        for field, spec in log.get('field_evidence', {}).items():
            url = spec['url']
            if url not in log.get('proof', {}):
                ok = sha(pages.get(url) or b'') == spec['sha256']
                (matched if ok else unresolved).append(url)
        exact = names.get('records', {}).get(key, {}).get('exact')
        status = '部分核验' if matched or exact else '待核验'
        if log['status'] == 'conflict':
            status = '存在争议'
        records[key] = dict(status=status, sha256=log['sha256'],
                            matched=sorted(set(matched)), review=sorted(set(unresolved)),
                            unavailable=[u for u in urls[key] if not pages.get(u)],
                            related=[name for name, ids in duplicates.items() if key in ids])
    return dict(date=str(datetime.date.today()), records=records, names=names)
