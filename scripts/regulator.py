"""Read-only regulatory leads. Review is required before any clinical use."""
import datetime
import hashlib
import io
import json
import re
import time
import xml.etree.ElementTree as ET
import zipfile
import zlib
from html.parser import HTMLParser
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import unquote, urljoin, urlsplit

from discover import feeds
from evidence import download, host

DOMAINS = {'www.cde.org.cn', 'www.nmpa.gov.cn', 'english.nmpa.gov.cn',
           'datasearch.nmpa.gov.cn', 'wbca.cde.org.cn'}
ROOTS = {k: feeds[k] for k in ('NMPA', 'NMPA英文', 'CDE')}
ROOTS['药品查询'] = 'https://www.nmpa.gov.cn/datasearch/home-index.html'
ROOTS['NMPA公告'] = 'https://www.nmpa.gov.cn/xxgk/ggtg/index.html'


class NoticeLinks(HTMLParser):
    """Keep the full visible anchor text, including nested spans."""
    def __init__(self):
        super().__init__()
        self.items = []
        self.headings = []
        self.heading = None
        self.label = ''
        self.target = None
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in ('title', 'h1'):
            self.heading = []
        if tag == 'a':
            self.target = dict(attrs).get('href')
            self.label = dict(attrs).get('title') or ''
            self.parts = []

    def handle_data(self, data):
        if self.heading is not None:
            self.heading.append(data)
        if self.target is not None:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag in ('title', 'h1') and self.heading is not None:
            self.headings.append(' '.join(''.join(self.heading).split()))
            self.heading = None
        if tag == 'a':
            if self.target:
                self.items.append((self.target, ' '.join(''.join(self.parts).split()), self.label))
            self.target = None
            self.parts = []


ATTACHMENT = re.compile(r'\.(?:docx?|xlsx?|pdf|zip)$', re.I)


def retrieve(url, fetch=download, pause=time.sleep):
    host(url, DOMAINS)
    for attempt in range(3):
        try:
            body = fetch(url, DOMAINS)
            digest = hashlib.sha256(body).hexdigest()
            parser = NoticeLinks()
            parser.feed(body.decode('utf-8', errors='replace'))
            leads, attachments, blocked = {}, {}, set()
            for href, title, label in parser.items:
                if href.startswith(('#', 'javascript:')):
                    continue
                try:
                    link = urljoin(url, href)
                    host(link, DOMAINS)
                except ValueError:
                    continue
                if link == url:
                    continue
                # Inspect the entire name before clipping or de-duplicating it.
                if (_draft(title, label, unquote(link)) or len(title) > 280
                        or (label and _final(label) and _key(label) != _key(title))):
                    blocked.add(link)
                if (ATTACHMENT.search(unquote(urlsplit(link).path)) or
                        ATTACHMENT.search(title)):
                    if link in attachments and _key(attachments[link]) != _key(title):
                        blocked.add(link)
                    attachments[link] = title[:280]
                    continue
                if re.search('参比制剂|上市|注册|批准|一致性|药品|approval|drug', _key(title), re.I):
                    if link in leads and _key(leads[link]) != _key(title):
                        blocked.add(link)
                    leads[link] = title[:280]
            status = '可提取线索' if leads or attachments else '未取得可解析正文'
            if not leads and not parser.items and re.search(rb'<body[^>]*>\s*</body>', body, re.I):
                status = '空正文或访问验证页'
            return dict(url=url, status=status, sha256=digest, leads=leads, attachments=attachments,
                        attempts=attempt+1, blocked=sorted(blocked),
                        headings=[h[:280] for h in parser.headings if h][:8],
                        ambiguous_heading=any(len(h) > 280 for h in parser.headings)
                        or len(parser.headings) > 8)
        except HTTPError as exc:
            reason = str(exc.code)
            if exc.code not in (429, 502, 503, 504):
                break
            retry = (exc.headers or {}).get('Retry-After', '')
            if retry and (not re.fullmatch('[0-9]{1,2}', retry) or int(retry) > 30):
                break
        except (OSError, HTTPException) as exc:
            reason, retry = type(exc).__name__, ''
        except ValueError:
            reason = '响应未通过安全或大小检查'
            break
        if attempt < 2:
            pause(max(2**(attempt+1), int(retry or 0)))
    return dict(url=url, status='待重查', reason=reason, attempts=attempt+1, leads={})


# Read only literal table text. Never synthesize a list label or fill a merge.
WORD_NS = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
MAX_DOC_XML = 4_000_000
MAX_TABLE_ROWS = 500
MAX_CELLS = 32
MAX_CELL_TEXT = 2000
MAX_WRAPPERS = 16
FINAL_NOTICE = re.compile(
    r'国家药监局关于发布(?:化学)?仿制药参比制剂目录[（(]第[一二三四五六七八九十百千万〇零0-9]+批[）)]的通告'
    r'(?:\s*[（(][0-9]{4}年第[0-9]+号[）)])?')
DRAFT = re.compile(r'征求|草案|草稿|征询|公示|撤销|撤回|作废|征意|draft|consultation', re.I)


def _key(text):
    return ''.join(text.split()).replace('（', '(').replace('）', ')')


def _draft(*parts):
    return any(DRAFT.search(_key(part)) for part in parts)


def _final(title):
    return len(title) <= 280 and FINAL_NOTICE.fullmatch(_key(title)) is not None


def _conflict(notice):
    # A heading is a cross-check, never permission to promote a discovery.
    titles = notice.get('headings', [])
    key = _key(notice['title'])
    return (notice.get('ambiguous_heading') or any(_draft(h) for h in titles) or
            any('参比制剂' in _key(h) and _key(h) != key for h in titles))


class DocxReview(ValueError):
    """Only fixed parser messages may be reported alongside the error type."""


def _document(body):
    if not 0 < len(body) <= 20_000_000 or not body.startswith(b'PK\x03\x04'):
        raise DocxReview('unexpected DOCX container')
    with zipfile.ZipFile(io.BytesIO(body)) as archive:
        parts = [p for p in archive.infolist() if p.filename == 'word/document.xml']
        if len(parts) != 1 or not 0 < parts[0].file_size <= MAX_DOC_XML:
            raise DocxReview('missing, ambiguous or oversized document XML')
        part = parts[0]
        if (part.flag_bits & 1 or part.compress_type not in
                (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)):
            raise DocxReview('unsupported document compression')
        with archive.open(part) as stream:
            xml = stream.read(MAX_DOC_XML + 1)
        if len(xml) != part.file_size:
            raise DocxReview('incomplete document XML')
    decoded = xml.decode('utf-8-sig')
    if ('\x00' in decoded or re.search(r'<!DOCTYPE|<!ENTITY', decoded, re.I)
            or re.match(r"""<\?xml\s+[^?]*encoding\s*=\s*['"](?!utf-8['"])""", decoded, re.I)):
        raise DocxReview('unsupported XML declarations')
    root = ET.fromstring(decoded)
    if (root.tag != WORD_NS + 'document' or len(root) != 1 or root[0].tag != WORD_NS + 'body'
            or (root.text or '').strip() or (root[0].tail or '').strip()):
        raise DocxReview('expected one Word document body')
    return root[0]


def _one(parent, name):
    matches = parent.findall(WORD_NS + name)
    if len(matches) > 1:
        raise DocxReview('duplicate Word property')
    return matches[0] if matches else None


# A property may contain tab stops (w:pPr/w:tabs/w:tab), never visible data.
_CONTENT = {WORD_NS + name for name in (
    'body', 'tbl', 'tr', 'tc', 'p', 'r', 't', 'sdt', 'sdtContent', 'altChunk',
    'ins', 'del', 'moveFrom', 'moveTo', 'cellIns', 'cellDel', 'cellMerge',
    'tcPrChange', 'trPrChange', 'tblPrChange', 'pPrChange', 'rPrChange',
    'showingPlcHdr', 'gridBefore', 'gridAfter', 'vanish', 'webHidden')}
_CONTENT.add('{http://schemas.openxmlformats.org/markup-compatibility/2006}AlternateContent')
_MARKERS = ('bookmarkStart', 'bookmarkEnd', 'proofErr', 'commentRangeStart', 'commentRangeEnd')


def _children(parent, wanted, props=(), depth=0):
    """Open transparent wrappers only at the current level, in source order."""
    if depth > MAX_WRAPPERS or (parent.text or '').strip():
        raise DocxReview('ambiguous Word content')
    for node in parent:
        name = node.tag.removeprefix(WORD_NS)
        if not node.tag.startswith(WORD_NS) or (node.tail or '').strip():
            raise DocxReview('unsupported namespace or mixed text')
        if name in wanted:
            yield node
        elif name in props or name in _MARKERS:
            if any(e.tag in _CONTENT for e in node.iter()):
                raise DocxReview('ambiguous or hidden content')
        elif name == 'sdt':
            content = _one(node, 'sdtContent')
            if content is None or (node.text or '').strip() or any(
                    (child.tail or '').strip() for child in node):
                raise DocxReview('missing or ambiguous sdtContent')
            for child in node:
                if child is not content and (
                    child.tag not in (WORD_NS + 'sdtPr', WORD_NS + 'sdtEndPr')
                    or any(e.tag in _CONTENT for e in child.iter())
                ):
                    raise DocxReview('ambiguous content control')
            # The wrapper must not introduce a second set of parent properties.
            yield from _children(content, wanted, (), depth + 1)
        elif name == 'customXml' or (name == 'hyperlink' and 'r' in wanted):
            allowed = ('customXmlPr',) if name == 'customXml' else ()
            yield from _children(node, wanted, allowed, depth + 1)
        else:
            if name == 'tbl':
                raise DocxReview('nested or misplaced table')
            # Includes revisions, text boxes and alternate branches.
            raise DocxReview('unsupported Word structure')


def _val(parent, name):
    node = _one(parent, name)
    if node is None:
        return None
    value = node.get(WORD_NS + 'val')
    if not value:
        raise DocxReview('missing Word property value')
    return value


def _merge(cell):
    props = _one(cell, 'tcPr')
    marks = {}
    if props is not None:
        for name in ('gridSpan', 'vMerge', 'hMerge'):
            node = _one(props, name)
            if node is None:
                continue
            if len(node) or (node.text or '').strip() or set(node.attrib) - {WORD_NS + 'val'}:
                raise DocxReview('unexpected merge content')
            value = node.get(WORD_NS + 'val')
            if name == 'gridSpan':
                if not re.fullmatch('[0-9]{1,3}', value or '') or not 1 <= int(value) <= MAX_CELLS:
                    raise DocxReview('invalid gridSpan')
            elif value not in (None, 'continue', 'restart'):
                raise DocxReview('invalid merge marker')
            marks[name] = value  # None retains a present element with no w:val.
    return marks


_BREAKS = {'tab': '\t', 'br': '\n', 'cr': '\n', 'noBreakHyphen': '\u2011',
           'softHyphen': '\u00ad', 'lastRenderedPageBreak': ''}
_RUN_ITEMS = ('t', *_BREAKS)


def _cell_text(cell, detail):
    return _paragraph_text(_children(cell, ('p',), ('tcPr',)), detail)


def _paragraph_text(nodes, detail):
    chunks = []
    size = 0
    paragraphs = 0
    for p in nodes:
        if paragraphs:
            chunks.append('\n')
            size += 1
            if size > MAX_CELL_TEXT:
                raise DocxReview('cell too large')
        paragraphs += 1
        ppr = _one(p, 'pPr')
        num = _one(ppr, 'numPr') if ppr is not None else None
        if num is not None:
            detail.setdefault('numbering', []).append(dict(
                paragraph=paragraphs, numId=_val(num, 'numId'), ilvl=_val(num, 'ilvl')))
        for run in _children(p, ('r',), ('pPr',)):
            start = size
            rpr = _one(run, 'rPr')
            align = _val(rpr, 'vertAlign') if rpr is not None else None
            if align not in (None, 'subscript', 'superscript', 'baseline'):
                raise DocxReview('unexpected vertical alignment')
            for node in _children(run, _RUN_ITEMS, ('rPr',)):
                if len(node) or (node.tag != WORD_NS + 't' and node.text):
                    raise DocxReview('unexpected inline content')
                tag = node.tag.removeprefix(WORD_NS)
                text = (node.text or '') if tag == 't' else _BREAKS[tag]
                chunks.append(text)
                size += len(text)
                if size > MAX_CELL_TEXT:
                    raise DocxReview('cell too large')
            # Retain literal text, including struck digits. Never silently delete a value.
            if rpr is not None and size > start:
                for mark in ('strike', 'dstrike'):
                    flag = _one(rpr, mark)
                    if flag is None:
                        continue
                    val = flag.get(WORD_NS + 'val', 'true')
                    if val not in ('true', 'on', '1', 'false', 'off', '0'):
                        raise DocxReview('invalid strike flag')
                    detail.setdefault('strikethrough', []).append(dict(
                        start=start, end=size, kind=mark, enabled=val in ('true', 'on', '1')))
            if align and size > start:
                detail.setdefault('vertical_align', []).append(
                    dict(start=start, end=size, value=align))
    if not paragraphs:
        raise DocxReview('missing cell paragraph')
    return ''.join(chunks)


def _extract_docx(body, *, expected_heading=None, historical=False):
    content = _document(body)
    headings = []
    tables, details, count = [], [], 0
    for block in _children(content, ('tbl', 'p'), ('sectPr',)):
        if block.tag == WORD_NS + 'p':
            # Do not return non-table paragraphs or overlook a table in a text box.
            if any(n.tag.rsplit('}', 1)[-1] in ('tbl', 'altChunk') for n in block.iter()):
                raise DocxReview('table outside supported flow')
            if expected_heading is not None:
                flags = {}
                text = _key(_paragraph_text((block,), flags))
                if text:
                    if tables or flags or len(headings) >= 2:
                        raise DocxReview('ambiguous reprint heading')
                    headings.append(text)
            continue
        if expected_heading is not None:
            allowed = {expected_heading}
            if historical:
                allowed.add(expected_heading.removeprefix('化学'))
            if len(headings) != 2 or headings[0] != '附件' or headings[1] not in allowed:
                raise DocxReview('unconfirmed document heading')
        grid = _one(block, 'tblGrid')
        if grid is not None and len(grid.findall(WORD_NS + 'gridCol')) > MAX_CELLS:
            raise DocxReview('grid limit exceeded')
        rows = []
        for row in _children(block, ('tr',), ('tblPr', 'tblGrid')):
            count += 1
            if count > MAX_TABLE_ROWS:
                raise DocxReview('row limit exceeded')
            cells, width = [], 0
            for cell in _children(row, ('tc',), ('trPr', 'tblPrEx')):
                merge = _merge(cell)
                width += int(merge.get('gridSpan', 1))
                if len(cells) >= MAX_CELLS or width > MAX_CELLS:
                    raise DocxReview('column limit exceeded')
                detail = dict(merge=merge) if merge else {}
                value = _cell_text(cell, detail)
                if detail:
                    details.append(dict(table=len(tables)+1, row=len(rows)+1,
                                        cell=len(cells)+1, **detail))
                cells.append(dict(text=value, merged=bool(merge)))
            if not cells:
                raise DocxReview('missing physical cells')
            rows.append(cells)
        if not rows:
            raise DocxReview('empty table')
        tables.append(rows)
    return tables, details


def docx_tables(body):
    """Keep the PR's physical cell schema. inspect_docx also returns sparse details."""
    return _extract_docx(body)[0]


def inspect_docx(url, fetch=download):
    def read():
        host(url, DOMAINS)
        return fetch(url, DOMAINS)
    return _inspect_file(url, read)


def catalogue_table(tables, *, historical=False):
    """Allow the older bilingual header only for primary-source checks.
    Rows may have vertically merged blanks or a final note spanning columns.
    """
    if len(tables) != 1 or len(tables[0]) < 2:
        return False
    header = [_key(c['text']) for c in tables[0][0]]
    expected = ['序号', '药品通用名称', '英文名', '规格', '持证商', '备注1', '备注2']
    if historical and len(header) == 7 and header[2] == '英文名称/商品名':
        expected[2] = header[2]
    return header == expected and any(
        len(row) == 7 and row[1]['text'].strip() for row in tables[0][1:])


def _inspect_file(url, read, *, expected_heading=None, historical=False):
    result = dict(url=url, status='待人工复核')
    try:
        body = read()
        if not isinstance(body, (bytes, bytearray)):
            raise DocxReview('expected DOCX bytes')
        result['sha256'] = hashlib.sha256(body).hexdigest()
        tables, details = _extract_docx(body, expected_heading=expected_heading, historical=historical)
        if expected_heading is not None and not catalogue_table(tables, historical=historical):
            raise DocxReview('unconfirmed reference table')
        result.update(tables=tables, status='仅表格线索' if tables else '未提取表格')
        if details:
            result['cell_details'] = details
    except (OSError, HTTPException, ValueError, RuntimeError, EOFError,
            zipfile.BadZipFile, zlib.error, ET.ParseError) as exc:
        result['status'] = '附件待重查'
        result['reason'] = 'zlib.error' if isinstance(exc, zlib.error) else type(exc).__name__
        if isinstance(exc, HTTPError):
            result['http_status'] = exc.code
        if isinstance(exc, DocxReview):
            result['issue'] = str(exc)
    return result


def _blocked_attachments(details, blocked_links=()):
    blocked = set(blocked_links)
    owners = {}
    for notice in details.values():
        blocked.update(notice.get('blocked', []))
        if (notice['consultation'] or _draft(notice['title'], unquote(notice.get('url', '')))
                or notice.get('blocked_notice') or _conflict(notice)):
            blocked.update(notice.get('attachments', {}))
        title = _key(notice['title'])
        for link, label in notice.get('attachments', {}).items():
            if _draft(label, unquote(link)):
                blocked.add(link)
            if not _final(title):
                continue
            # Do not let a duplicate URL erase a different batch or announcement.
            if owners.setdefault(link, title) != title:
                blocked.add(link)
            numbers = re.findall(r'20[0-9]{2}年第[0-9]+号', _key(label))
            batches = re.findall(r'第[一二三四五六七八九十百千万〇零0-9]+批', _key(label))
            if (any('(' + b + ')' not in title for b in batches) or
                    any('(' + n + ')' not in title and n != notice.get('attachment_number')
                        for n in numbers) and ('年第' in title or notice.get('attachment_number'))):
                blocked.add(link)
    return blocked


def _eligible_attachments(details, blocked_links):
    # A matching title is a discovery filter, never a publication decision.
    results = {}
    blocked = _blocked_attachments(details, blocked_links)
    for url, notice in details.items():
        try:
            host(url, DOMAINS)
        except ValueError:
            continue
        if (url in blocked or _draft(unquote(url)) or not _final(notice['title'])
                or notice.get('blocked_notice') or notice['consultation'] or _conflict(notice)):
            continue
        for link, title in notice.get('attachments', {}).items():
            if len(results) >= 2:
                return results
            if link in results or link in blocked:
                continue
            try:
                host(link, DOMAINS)
                path = unquote(urlsplit(link).path)
            except ValueError:
                continue
            if path.lower().endswith('.docx') or title.lower().endswith('.docx'):
                results[link] = url
    return results


def inspect_notice_attachments(details, fetch=download, *, blocked_links=(), require_catalogue=False):
    review = {}
    for link, url in _eligible_attachments(details, blocked_links).items():
        title = details[url]['title']
        if require_catalogue:
            # The 2022 originals have two heading variants, both with a batch number.
            batch = _key(title).split('参比制剂目录', 1)[1].split('的通告', 1)[0]
            item = _inspect_file(link, lambda: fetch(link, DOMAINS), historical=True,
                                 expected_heading='化学仿制药参比制剂目录' + batch)
        else:
            item = inspect_docx(link, fetch)
        review[link] = dict(item, notice_url=url, notice_title=title)
    return review


def collect(fetch=download, *, search_index=None, reprint_fetch=None, exchange_fetch=None,
            require_catalogue=False):
    roots = {name: retrieve(url, fetch) for name, url in ROOTS.items()}
    # CDE's public homepage often contains only the selection policy. The
    # dedicated title search is rendered dynamically. Never seed a notice URL.
    if search_index is None and fetch is download:
        from cde_index import search as search_index
    if search_index is not None and not any(
            _final(t) and u not in root.get('blocked', [])
            for root in roots.values() for u, t in root['leads'].items()):
        roots['CDE专栏检索'] = search_index()
    if reprint_fetch is None and fetch is download:
        reprint_fetch = download
    if exchange_fetch is None and fetch is download:
        exchange_fetch = download
    return collect_notices(roots, fetch, reprint_fetch=reprint_fetch,
                           exchange_fetch=exchange_fetch, require_catalogue=require_catalogue)


def collect_notices(roots, fetch=download, *, reprint_fetch=None, exchange_fetch=None,
                    require_catalogue=False):
    candidates = {}
    blocked = {link for root in roots.values() for link in root.get('blocked', [])}
    for root in roots.values():
        for url, title in root['leads'].items():
            if '参比制剂' not in _key(title):
                continue
            try:
                host(url, DOMAINS)
            except ValueError:
                continue
            if _key(candidates.setdefault(url, title)) != _key(title):
                blocked.add(url)

    index_leads = roots.get('CDE专栏检索', {}).get('leads', {})

    def priority(url):
        if url in blocked or _draft(candidates[url], unquote(url)):
            return 2
        return 0 if _final(candidates[url]) else 1

    def read_notice(url):
        title = candidates[url]
        notice = dict(retrieve(url, fetch), title=title, consultation=_draft(title))
        from_index = url in index_leads
        confirmed_title = any(_key(h) == _key(title) for h in notice.get('headings', []))
        if (url in blocked or _draft(unquote(url)) or _conflict(notice)
                or (from_index and not confirmed_title)):
            notice['blocked_notice'] = True
        return notice

    ordered = sorted(candidates, key=priority)
    # Keep one global ceiling of six detail pages and two DOCX attempts.
    # When no national DOCX is available, prefer actual reprints to policy links.
    details, paused = {}, set()

    def visit(url):
        domain = urlsplit(url).hostname
        if domain in paused or url in details:
            return
        details[url] = read_notice(url)
        if details[url].get('reason') in ('401', '403', '412', '429'):
            paused.add(domain)

    for url in ordered:
        if len(details) >= 6 or priority(url) != 0:
            break
        visit(url)
    review = {}
    if (reprint_fetch is not None and len(details) < 6
            and not _eligible_attachments(details, blocked)):
        from shaanxi import discover_reprints
        # A link on a provincial site is not proof of national publication.
        # Follow at most one such public detail link, within the same budget.
        refused = any(row.get('reason') in ('401', '403', '429') and
                      row.get('url', '').startswith('https://www.nmpa.gov.cn/')
                      for row in [*roots.values(), *details.values()])
        exclude = _blocked_attachments(details, blocked) | set(details)
        fallback = discover_reprints(reprint_fetch, 6 - len(details),
                                      issuer_fetch=None if refused or 'www.nmpa.gov.cn' in paused else fetch,
                                      exchange_fetch=None if refused else exchange_fetch,
                                      current_fetch=fetch if require_catalogue and fetch is download else None,
                                      exclude=exclude)
        if fallback['current']:
            roots['近期候选'] = fallback['current']
        if fallback['exchange']:
            roots['交流中心转载'] = fallback['exchange']
        roots['陕西省药监局转载'] = fallback['index']
        details.update(fallback['notices'])
        review.update(fallback['attachment_review'])
    if not review:
        for url in ordered:
            if len(details) >= 6:
                break
            visit(url)
        review = inspect_notice_attachments(details, fetch, blocked_links=blocked,
                                             require_catalogue=require_catalogue)
    return dict(date=datetime.date.today().isoformat(), roots=roots, notices=details,
                attachment_review=review)


def submission_checks(logs, pages):
    from evidence import check_snapshot
    from intake import TOOLS
    checks = {}
    for path in sorted(Path('submissions').glob('*.json')):
        for item in json.loads(path.read_text()):
            key = item['id']
            log = logs['tools' if item['kind'] in TOOLS else 'drug'].get(key, {})
            status = '等待原件审核'
            if item['decision'] == 'reviewed' and log.get('submission') == item:
                try:
                    proofs = log['proof']
                    ok = bool(proofs) and all(check_snapshot(url, pages[url], spec)
                                              for url, spec in proofs.items())
                    status = '已入库且原件字段复现' if ok else '需复核差异'
                except Exception as exc:
                    status = '原件暂不可复现 ' + type(exc).__name__
            checks[key] = dict(file=str(path), status=status)
    return checks
