"""Current NMPA file leads, kept outside the verified publication chains.

The third-party index is a link locator only. Neither its file copies nor its
HTML can satisfy the national-file gate. No URL, date or batch is supplied by CI.
"""
from datetime import date
import re

from regulator import _draft, _final, _inspect_file, _key
from shaanxi import _links, _page

ASSOCIATION = 'www.cncsdr.org'
LIST = 'https://' + ASSOCIATION + '/ggtz/ggzz/'
PUBLICATION = re.compile(re.escape(LIST) + r'20[0-9]{4}/t20[0-9]{6}_[0-9]+[.]html')
LOCATOR = 'gmphot.com'
INDEX = 'https://' + LOCATOR + '/regulations?source=nmpa-regulations'
RECORD = re.compile(r'https://gmphot[.]com/regulations/[0-9]+')
ISSUER = 'www.nmpa.gov.cn'
ARTICLE = re.compile(r'https://www[.]nmpa[.]gov[.]cn/xxgk/ggtg/ypggtg/ypqtggtg/([0-9]{17})[.]html')
FILE = re.compile(r'https://www[.]nmpa[.]gov[.]cn/directory/web/nmpa/images/[0-9]{19}[.]docx')
NUMBER = re.compile(r'[(](20[0-9]{2}年第[0-9]+号)[)]$')


def _index(fetch, root, where, site, pattern):
    record = dict(url=where, status='待重查')
    root['pages'].append(record)
    page = _page(where, fetch, record, site, retries=1)
    if page is None:
        return {}
    names, urls, conflicts = {}, {}, set()
    for url, name, label in _links(page, where, pattern, site):
        if label not in ('', name) or urls.setdefault(url, name) != name:
            conflicts.add(url)
        if _final(name) and NUMBER.search(name) and names.setdefault(name, url) != url:
            conflicts.update((url, names[name]))
    items = {k: v for k, v in names.items() if v not in conflicts}
    record.update(status='有候选' if items else '未识别合规标题', count=len(items))
    return items


def locate(fetch, index, excluded):
    root = dict(url=LIST, status='待重查', leads={}, pages=[], verified=False)
    association = _index(fetch, root, LIST, ASSOCIATION, PUBLICATION)
    known = {_key(t): u for u, t in index['unverified_national_links'].items()
             if ARTICLE.fullmatch(u) and u not in excluded}
    if association:
        root['association_first'] = next(iter(association))
    if not association and not known:
        return root, None
    hints = _index(fetch, root, INDEX, LOCATOR, RECORD)
    if not hints:
        return root, None
    # Respect the independent listing order. Do not choose an old success
    # when the newest title on the same list cannot be matched.
    title = next(iter(association or known))
    root.update(candidate=title, reference=association.get(title) or known[title])
    if title not in hints:
        root['reason'] = '首条候选未交叉匹配'
        return root, None
    url = hints[title]
    detail = dict(url=url, title=title, status='待重查', consultation=False,
                  blocked_notice=True, attachments={}, source='外部索引定位，禁止作审核证据')
    page = _page(url, fetch, detail, LOCATOR)
    if page is None:
        root['reason'] = detail['reason']
        return root, detail
    publications = list(_links(page, url, ARTICLE, ISSUER))
    files = list(_links(page, url, FILE, ISSUER))
    text = _key(''.join(page.text))
    number = NUMBER.search(title)[1]
    heading = title.split('关于发布', 1)[1].split('的通告', 1)[0]
    headings = [_key(h) for h in page.headings]
    if (headings.count(title) != 1 or _draft(text, *headings)
            or '现发布' + heading + '。' not in text or '特此通告' not in text
            or '附件：' + heading not in text or '国家药品监督管理局' + number + '通告附件.docx' not in text
            or any(n != number for n in re.findall(r'20[0-9]{2}年第[0-9]+号', text))
            or len(publications) != 1 or len(files) != 1):
        root.update(reason='标题、文号、正文或原站链接不唯一',
                    article_links=len(publications), file_links=len(files))
        return root, detail
    article, name, label = publications[0]
    link, anchor, other = files[0]
    stamp = ARTICLE.fullmatch(article)[1][:8]
    if (article in excluded or link in excluded or known.get(title, article) != article
            or not name.startswith('官方页面') or not anchor.startswith('官方原档')
            or _draft(label, other) or stamp[:4] != number[:4]
            or '发布时间：' + stamp[:4] + '-' + stamp[4:6] + '-' + stamp[6:8] not in text):
        root['reason'] = '索引冲突或链接未确认'
        return root, detail
    try:
        signed, = re.findall(r'国家药监局(20[0-9]{2})年([0-9]{1,2})月([0-9]{1,2})日', text)
        signed_on = date(*map(int, signed))
        if signed[0] != number[:4] or signed_on > date.fromisoformat(stamp):
            raise ValueError
    except ValueError:
        root['reason'] = '未核实落款'
        return root, detail
    root.update(status='原发页关联待核验', article=article, file=link, locator=url,
                signed_on=signed_on.isoformat(), expected_heading=heading)
    return root, detail


def inspect_candidate(root, fetch):
    link = root['file']
    root['observation'] = _inspect_file(link, lambda: fetch(link, {ISSUER}),
                                        expected_heading=root['expected_heading'])
