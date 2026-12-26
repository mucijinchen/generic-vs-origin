"""Read-only PR check. Run the production collector and keep only a review artifact."""
import json
from pathlib import Path
import re

from regulator import collect


def verified(report):
    docs = report['attachment_review']
    if not 0 < len(docs) <= 2 or len(report['notices']) > 6:
        return False
    for url, doc in docs.items():
        detail = doc.get('notice_url')
        notice = report['notices'].get(detail, {})
        if (doc.get('status') != '仅表格线索' or not doc.get('tables')
                or not re.fullmatch('[0-9a-f]{64}', doc.get('sha256', ''))
                or doc.get('url') != url or url not in notice.get('attachments', {})
                or notice.get('blocked_notice') or notice.get('consultation')
                or notice.get('title') != doc.get('notice_title')
                or not any(detail in root['leads'] for root in report['roots'].values())):
            return False
    return True


def main():
    report = collect()
    Path('regulator-leads.json').write_text(json.dumps(report, ensure_ascii=False),
                                            encoding='utf-8')
    for name, root in report['roots'].items():
        code = root.get('http_status') or root.get('reason', '')
        print(name, root['status'], code, 'leads', len(root['leads']))
    for doc in report['attachment_review'].values():
        counts = [(len(t), sum(map(len, t))) for t in doc.get('tables', [])]
        print(doc.get('source', '监管公告'), doc['status'], doc.get('sha256'), counts)
    if not verified(report):
        raise SystemExit('Live DOCX collection incomplete. See the regulator-leads artifact.')


if __name__ == '__main__':
    main()
