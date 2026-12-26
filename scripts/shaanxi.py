"""Official reprints for discovery only. Not an evidence or release allowlist."""
from collections import deque
from datetime import date
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.parse import unquote, urljoin
import re

from evidence import host, sha
from regulator import NoticeLinks, _draft, _final, _inspect_file, _key, retrieve

SITE = 'mpa.shaanxi.gov.cn'
ROOT = 'https://' + SITE + '/ztzl/ypzcgl/fzyyzxpj/'
LISTS = (ROOT, ROOT + 'index_1.html')
DETAIL = re.compile(re.escape(ROOT) + r'[0-9]{6}/t[0-9]{8}_[0-9]+[.]html')
FILE = re.compile(re.escape(ROOT) + r'[0-9]{6}/P[0-9]+[.]docx')
LABEL = re.compile(r'国家(?:药品监督管理局|药监局)(20[0-9]{2}年第[0-9]+号)通告附件[.]docx')
SOURCE = '陕西省药品监督管理局转载'
NATIONAL = re.compile(r'https://www[.]nmpa[.]gov[.]cn/xxgk/ggtg/ypggtg/ypqtggtg/[0-9]+[.]html')


class _Page(NoticeLinks):
    def __init__(self):
        super().__init__()
        self.text = []
        self.body = False
        self.skip = False
        self.titles = []

    def handle_starttag(self, tag, attrs):
        if tag == 'body':
            self.body = True
        if tag in ('script', 'style'):
            self.skip = True
        super().handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        if tag == 'body':
            self.body = False
        if tag in ('script', 'style'):
            self.skip = False
        if tag == 'title' and self.heading is not None:
            self.titles.append(_key(''.join(self.heading)))
        super().handle_endtag(tag)

    def handle_data(self, data):
        if self.skip:
            return
        if self.body and self.target is None:
            self.text.append(data)
        super().handle_data(data)


def _page(url, fetch, record, site=SITE):
    try:
        body = fetch(url, {site})
        record['sha256'] = sha(body)
        page = _Page()
        page.feed(body.decode('utf-8-sig'))
        page.close()
        return page
    except (HTTPException, OSError, ValueError) as e:
        record.update(status='待重查', reason=str(e.code) if isinstance(e, HTTPError)
                      else type(e).__name__)
        return None


def _links(page, base, pattern, site=SITE):
    for href, name, label in page.items:
        try:
            url = urljoin(base, href)
            host(url, {site})
        except ValueError:
            continue
        if pattern.fullmatch(url):
            yield url, _key(name), _key(label)


def _candidates(index, fetch):
    # Interleave recent and older entries across the first two listing pages.
    # The first several notices can all be .doc; never convert them as DOCX.
    queues, blocked = [], set()
    excluded = set()
    for url in LISTS:
        record = dict(url=url, status='未取得可解析正文')
        index['pages'].append(record)
        page = _page(url, fetch, record)
        if page is None:
            break
        # Keep links pointing back to the national issuer visible, but never
        # interpret a reference on this site as a verified national document.
        for href, name, label in page.items:
            if not NATIONAL.fullmatch(href):
                continue
            refs = index['unverified_national_links']
            if (not _final(name) or _key(label) not in ('', _key(name)) or
                    _key(refs.setdefault(href, name)) != _key(name)):
                excluded.add(href)
        entries = {}
        for link, name, label in _links(page, url, DETAIL):
            if (not _final(name) or label not in ('', name) or
                    index['leads'].setdefault(link, name) != name):
                blocked.add(link)
            else:
                entries[link] = name
        if entries:
            record.update(status='可提取线索', count=len(entries))
            queues.append(deque(entries))
    for href in excluded:
        index['unverified_national_links'].pop(href, None)
    index['blocked'] = sorted(blocked)
    if set(index['leads']) - blocked:
        index['status'] = '可提取线索'
    seen = set(blocked)
    while any(queues):
        for newest in (True, False):
            for queue in queues:
                if queue:
                    url = queue.popleft() if newest else queue.pop()
                    if url not in seen:
                        seen.add(url)
                        yield url, index['leads'][url]


def _confirm(page, url, title, links, notice):
    if not links:
        return None, '无同目录 DOCX'
    # Count all DOCX anchors before narrowing by host and path.
    count = sum('.docx' in (unquote(h) + n + label).lower() for h, n, label in page.items)
    if len(links) != 1 or count != 1:
        return None, '附件不唯一'
    link, filename, label = links[0]
    match = LABEL.fullmatch(filename)
    if (not match or label not in ('', filename) or
            link.rsplit('/', 1)[0] != url.rsplit('/', 1)[0]):
        return None, '文号或附件路径不符'

    name = title.split('关于发布', 1)[1].split('的通告', 1)[0]
    heading = name if name.startswith('化学') else '化学' + name
    text = _key(''.join(page.text))
    titles = [_key(h).removesuffix('-陕西省药品监督管理局') for h in page.headings if _key(h)]
    # The bilingual site masthead is an H1, separate from the article.
    agency = '陕西省药品监督管理局'
    mastheads = (agency, agency + 'ShaanxiMedicalProductsAdministration')
    if (page.titles != [title + '-' + agency] or title not in text or
            any(h != title and h not in mastheads for h in titles)):
        return None, '列表与详情标题不符'
    if '来源：国家药监局' not in text or _draft(text):
        return None, '来源不符或非正式文本'
    if '现发布' + name + '。' not in text or '特此通告' not in text:
        return None, '发布正文不符'
    if '附件：' + heading not in text:
        return None, '附件名称不符'
    if set(re.findall(r'仿制药参比制剂目录[(]第[^()]{1,20}批[)]', text)) != {
            name.removeprefix('化学')}:
        return None, '正文批次冲突'
    if any(n != match[1] for n in re.findall(r'20[0-9]{2}年第[0-9]+号', text)):
        return None, '正文文号冲突'
    signed = re.findall(r'国家药监局(20[0-9]{2})年([0-9]{1,2})月([0-9]{1,2})日', text)
    if len(signed) != 1 or signed[0][0] != match[1][:4]:
        return None, '落款年份不符'
    try:
        signed_on = date(*map(int, signed[0]))
    except ValueError:
        return None, '落款日期无效'
    notice.update(signed_on=signed_on.isoformat(), attachment_number=match[1])
    return heading, None


CENTER = 'www.ccfdie.org'
ARCHIVE = 'https://' + CENTER + '/zryyxxw/yaop/cfdatz/'
ISSUER_FILE = re.compile(r'https://www[.]nmpa[.]gov[.]cn/directory/web/nmpa/images/[0-9]+[.]docx')


def _exchange(fetch, exclude):
    """One announcement on the exchange center's public bulletin archive.
    A direct link to an NMPA file is not a direct NMPA announcement page.
    """
    listing = ARCHIVE + 'A030503index_7.htm'
    root = dict(url=listing, status='待重查', leads={}, source='中国食品药品国际交流中心转载')
    index = _page(listing, fetch, root, CENTER)
    if not index:
        return root, None, None
    path = re.compile(re.escape(ARCHIVE) + r'webinfo/20[0-9]{2}/[01][0-9]/[0-9]+[.]htm')
    blocked = set(exclude)
    for url, title, label in _links(index, listing, path, CENTER):
        if (not _final(title) or label not in ('', title)
                or root['leads'].setdefault(url, title) != title):
            blocked.add(url)
    for url, title in sorted(root['leads'].items(), reverse=True):
        number = re.search(r'[(](20[0-9]{2}年第[0-9]+号)[)]$', title)
        if url in blocked or not number:
            continue
        root['status'] = '可提取线索'
        notice = dict(url=url, title=title, source=root['source'], consultation=False,
                      status='待重查', blocked_notice=True, attachments={})
        page = _page(url, fetch, notice, CENTER)
        if not page:
            return root, notice, None
        text = _key(''.join(page.text))
        name = title.split('关于发布', 1)[1].split('的通告', 1)[0]
        heading = '化学' + name.removeprefix('化学')
        signed = re.findall(r'国家药监局(20[0-9]{2})年([0-9]{1,2})月([0-9]{1,2})日', text)
        links = list(_links(page, url, ISSUER_FILE, 'www.nmpa.gov.cn'))
        notice['attachments'] = {u: t for u, t, _ in links}
        if (len(page.titles) != 1 or page.titles[0].rstrip('-') != title or title not in text
                or _draft(text) or '摘自：国家药监局网站' not in text or '特此通告' not in text
                or '现发布' + name + '。' not in text or len(signed) != 1
                or signed[0][0] != number[1][:4]
                or any(n != number[1] for n in re.findall(r'20[0-9]{2}年第[0-9]+号', text))
                or any(n != name.removeprefix('化学') for n in
                       re.findall(r'仿制药参比制剂目录[(]第[^()]{1,20}批[)]', text))):
            notice['reason'] = '未核实公告标题、来源或落款'
            return root, notice, None
        if (len(links) != 1 or links[0][0] in blocked or links[0][1] != heading
                or links[0][2] not in ('', heading) or
                sum('.docx' in (unquote(h)+t+l).lower() for h, t, l in page.items) != 1):
            notice['reason'] = '未核实唯一原站附件'
            return root, notice, None
        try:
            signed_on = date(*map(int, signed[0]))
        except ValueError:
            notice['reason'] = '落款日期无效'
            return root, notice, None
        link = links[0][0]
        notice.update(signed_on=signed_on.isoformat(), attachment_number=number[1],
                      status='可提取线索', blocked_notice=False)
        doc = _inspect_file(link, lambda: fetch(link, {'www.nmpa.gov.cn'}), expected_heading=heading)
        return root, notice, dict(doc, source=notice['source'], notice_url=url, notice_title=title)
    root['status'] = '未取得可解析正文'
    return root, None, None


def _issuer(index, fetch, exclude):
    """Check one numbered bulletin on the issuing agency's own host."""
    for url, name in index['unverified_national_links'].items():
        number = re.search(r'[(](20[0-9]{2}年第[0-9]+号)[)]$', _key(name))
        if (url in exclude or not number or
                not re.search(r'/[0-9]{17}[.]html$', url)):
            continue
        page = retrieve(url, fetch)
        notice = dict(page, title=name, consultation=False, source='国家药监局（省局索引）',
                      blocked_notice=True)
        notice.setdefault('attachments', {})
        index['issuer_check'] = dict(url=url, title=name, status='待重查',
                                     reason=page.get('reason', '未核实标题或附件'))
        titles = [_key(t) for t in page.get('headings', [])]
        files = [(u, _key(label)) for u, label in page.get('attachments', {}).items()
                 if u.lower().endswith('.docx') or label.lower().endswith('.docx')]
        if (page.get('ambiguous_heading') or _key(name) not in titles or
                any(_draft(h) or ('参比制剂' in h and h != _key(name)) for h in titles)
                or len(files) != 1):
            return notice, None
        link, label = files[0]
        match = LABEL.fullmatch(label)
        if (link in page['blocked'] or link in exclude or not match or
                match[1] != number[1] or not re.fullmatch(
                    r'https://www[.]nmpa[.]gov[.]cn/directory/web/nmpa/images/[0-9]+[.]docx', link)):
            return notice, None
        batch = _key(name).split('参比制剂目录', 1)[1].split('的通告', 1)[0]
        doc = _inspect_file(link, lambda: fetch(link, {'www.nmpa.gov.cn'}),
                            expected_heading='化学仿制药参比制剂目录' + batch)
        notice['blocked_notice'] = False
        notice['attachment_number'] = number[1]
        index['issuer_check'] = dict(url=url, title=name, status=doc['status'])
        index['leads'][url] = name
        return notice, dict(doc, source=notice['source'], notice_url=url, notice_title=name)
    return None, None


def discover_reprints(fetch, limit, *, issuer_fetch=None, exclude=(), exchange_fetch=None):
    index = dict(url=ROOT, status='待重查', leads={}, pages=[], source=SOURCE,
                 unverified_national_links={})
    details, pending, review = {}, {}, {}
    blocked = set()
    candidates = list(_candidates(index, fetch))
    if issuer_fetch is not None and limit > 0:
        issuer, doc = _issuer(index, issuer_fetch, exclude)
        if issuer:
            details[issuer['url']] = issuer
        if doc:
            review[doc['url']] = doc
            index['unverified_national_links'].pop(issuer['url'])
    exchange = None
    if exchange_fetch and not review and len(details) < limit:
        exchange, item, doc = _exchange(exchange_fetch, exclude)
        if item:
            details[item['url']] = item
        if doc:
            review[doc['url']] = doc
    for url, title in candidates:
        if len(details) >= limit:
            break
        notice = dict(url=url, title=title, consultation=False, source=SOURCE,
                      status='待重查', attachments={})
        details[url] = notice
        page = _page(url, fetch, notice)
        if page is None:
            continue
        links = list(_links(page, url, FILE))
        notice['attachments'] = {link: name for link, name, _ in links}
        heading, reason = _confirm(page, url, title, links, notice)
        if not heading:
            notice.update(blocked_notice=True, reason=reason)
            blocked.update(notice['attachments'])
            continue
        notice.update(status='可提取线索')
        link = links[0][0]
        if link in pending:
            blocked.add(link)
        pending[link] = (url, title, heading)

    for notice in details.values():
        if blocked.intersection(notice['attachments']) and not notice.get('blocked_notice'):
            notice.update(blocked_notice=True, status='待重查', reason='附件归属冲突')
    for link, (url, title, heading) in pending.items():
        if link in blocked:
            continue
        if len(review) >= 2:
            break
        item = _inspect_file(link, lambda: fetch(link, {SITE}), expected_heading=heading)
        review[link] = dict(item, source=SOURCE, notice_url=url, notice_title=title)
    return dict(index=index, exchange=exchange, notices=details, attachment_review=review)
