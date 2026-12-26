"""Read-only live check. No review decision, intake, or publication."""
import argparse
import json
from pathlib import Path
import re

from evidence import host
from regulator import (_blocked_attachments, _conflict, _draft, _final, _key,
                       catalogue_table, collect)
from shaanxi import CENTER_DETAIL, CENTER_SOURCE, DETAIL, FILE, ISSUER_FILE, SOURCE

NATIONAL = {'www.nmpa.gov.cn', 'www.cde.org.cn'}
DIRECT = '国家站详情和附件'
LINKED = '转载详情和国家站附件'
LOCAL = '省局转载详情和附件'


def _origin(notice, url):
    detail = notice['url']
    if CENTER_DETAIL.fullmatch(detail) and ISSUER_FILE.fullmatch(url):
        if notice.get('source') == CENTER_SOURCE:
            return LINKED
    elif DETAIL.fullmatch(detail) and FILE.fullmatch(url):
        if (notice.get('source') == SOURCE and
                detail.rsplit('/', 1)[0] == url.rsplit('/', 1)[0]):
            return LOCAL
    else:
        host(detail, NATIONAL)
        host(url, NATIONAL)
        if _key(notice['title']) in map(_key, notice.get('headings', [])):
            return DIRECT
    raise ValueError('unconfirmed provenance')


def _chain(report, url, doc, blocked):
    detail = doc['notice_url']
    notice = report['notices'][detail]
    title = notice['title']
    kind = _origin(notice, url)
    roots = [r for r in report['roots'].values() if detail in r['leads']]
    if (not roots or any(_key(r['leads'][detail]) != _key(title) for r in roots)
            or detail in blocked or url in blocked or not _final(title)
            or notice['url'] != detail or notice['status'] != '可提取线索'
            or notice.get('blocked_notice') or notice['consultation'] or _conflict(notice)
            or doc['notice_title'] != title or doc['url'] != url
            or doc.get('source') != notice.get('source')
            or _draft(notice['attachments'][url], url, detail)
            or not all(re.fullmatch('[0-9a-f]{64}', x['sha256']) for x in (doc, notice))
            or doc['status'] != '仅表格线索'
            or not catalogue_table(doc['tables'], historical=kind == DIRECT)):
        raise ValueError('incomplete discovery chain')
    if kind != DIRECT and not (notice.get('signed_on') and notice.get('attachment_number')):
        raise ValueError('missing reprint metadata')
    return kind


def coverage(report):
    docs = report['attachment_review']
    candidate = report['roots'].get('近期候选', {}).get('observation')
    if candidate is not None and (len(docs) != 1 or candidate.get('status') != '仅表格线索'):
        return {}
    if not 0 < len(docs) <= 2 or len(report['notices']) > 6:
        return {}
    try:
        excluded = {u for r in report['roots'].values() for u in r.get('blocked', [])}
        blocked = _blocked_attachments(report['notices'], excluded)
        return {url: _chain(report, url, doc, blocked) for url, doc in docs.items()}
    except (KeyError, TypeError, IndexError, AttributeError, ValueError):
        return {}


def verified(report, *, require_issuer_file=False, require_direct=False):
    origins = coverage(report).values()
    if require_direct:
        return DIRECT in origins
    if require_issuer_file:
        return DIRECT in origins or LINKED in origins
    return bool(origins)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--require-issuer-file', action='store_true',
                        help='Require at least one DOCX from NMPA or CDE.')
    parser.add_argument('--require-direct', action='store_true',
                        help='Require both the notice and its DOCX on NMPA or CDE.')
    opts = parser.parse_args()
    report = collect(require_catalogue=True)
    report['verified_chains'] = coverage(report)
    Path('regulator-leads.json').write_text(json.dumps(report, ensure_ascii=False),
                                            encoding='utf-8')
    for name, root in report['roots'].items():
        code = root.get('http_status') or root.get('reason', '')
        print(name, root['status'], code, 'leads', len(root['leads']))
        if name == '近期候选':
            observation = root.get('observation', {})
            print('来源 近期候选，仅待核查', observation.get('status'), observation.get('sha256'))
        if root.get('issuer_check'):
            item = root['issuer_check']
            print('国家站公告详情', item['status'], item.get('reason', ''))
    for url, doc in report['attachment_review'].items():
        counts = [(len(t), sum(map(len, t))) for t in doc.get('tables', [])]
        print('来源', report['verified_chains'].get(url, '未通过整链检查'),
              doc['status'], doc.get('sha256'), counts)
    if not verified(report, **vars(opts)):
        raise SystemExit('Live DOCX collection incomplete. See the regulator-leads artifact.')


if __name__ == '__main__':
    main()
