"""Read-only regulatory leads. Review is required before any clinical use."""
import datetime
import hashlib
import io
import json
import re
import time
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from html.parser import HTMLParser
from urllib.error import HTTPError
from urllib.parse import unquote, urljoin, urlsplit

from discover import feeds
from evidence import download, host

DOMAINS = {'www.cde.org.cn', 'www.nmpa.gov.cn', 'english.nmpa.gov.cn',
           'datasearch.nmpa.gov.cn', 'wbca.cde.org.cn'}
ROOTS = {k: feeds[k] for k in ('NMPA', 'NMPA英文', 'CDE')}
ROOTS['药品查询'] = 'https://www.nmpa.gov.cn/datasearch/home-index.html'


class NoticeLinks(HTMLParser):
    """Keep the full visible anchor text, including nested spans."""
    def __init__(self):
        super().__init__()
        self.items = []
        self.target = None
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag == 'a':
            self.target = dict(attrs).get('href')
            self.parts = []

    def handle_data(self, data):
        if self.target is not None:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag == 'a':
            if self.target:
                self.items.append((self.target, ' '.join(''.join(self.parts).split())))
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
            leads, attachments = {}, {}
            for href, title in parser.items:
                if href.startswith(('#', 'javascript:')):
                    continue
                link = urljoin(url, href)
                try:
                    host(link, DOMAINS)
                except ValueError:
                    continue
                if link == url:
                    continue
                if (ATTACHMENT.search(unquote(urlsplit(link).path)) or
                        ATTACHMENT.search(title)):
                    attachments[link] = title[:280]
                    continue
                if re.search('参比制剂|上市|注册|批准|一致性|药品|approval|drug', title, re.I):
                    leads[link] = title[:280]
            status = '可提取线索' if leads or attachments else '未取得可解析正文'
            if not leads and not parser.items and re.search(rb'<body[^>]*>\s*</body>', body, re.I):
                status = '空正文或访问验证页'
            return dict(url=url, status=status, sha256=digest, leads=leads, attachments=attachments,
                        attempts=attempt+1)
        except HTTPError as exc:
            reason = str(exc.code)
            if exc.code not in (429, 502, 503, 504):
                break
            retry = exc.headers.get('Retry-After', '')
            if retry and (not retry.isdigit() or int(retry) > 30):
                break
        except OSError as exc:
            reason, retry = type(exc).__name__, ''
        except ValueError:
            reason = '响应未通过安全或大小检查'
            break
        if attempt < 2:
            pause(max(2**(attempt+1), int(retry or 0)))
    return dict(url=url, status='待重查', reason=reason, attempts=attempt+1, leads={})



# A bounded, read-only extraction of physical table cells, not a regulatory decision.
# No inferred headers, merged-cell fill-down, product match, or clinical claims.
WORD_NS = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
MAX_DOC_XML = 4_000_000
MAX_TABLE_ROWS = 500
MAX_CELLS = 32
MAX_CELL_TEXT = 2000
FINAL_NOTICE = re.compile(r'^国家药监局关于发布(?:化学)?仿制药参比制剂目录[（(]第[^）)]+[）)]的通告')


def docx_tables(body):
    with zipfile.ZipFile(io.BytesIO(body)) as archive:
        parts = [part for part in archive.infolist() if part.filename == 'word/document.xml']
        if len(parts) != 1 or not 0 < parts[0].file_size <= MAX_DOC_XML:
            raise ValueError('missing, ambiguous or oversized document XML')
        xml = archive.read(parts[0])
    # Reject DTD/entity declarations and alternate encodings before XML parsing.
    decoded = xml.decode('utf-8-sig')
    if '\x00' in decoded or re.search(r'<!DOCTYPE|<!ENTITY', decoded, re.I):
        raise ValueError('unsupported XML declarations')
    root = ET.fromstring(decoded)
    w = WORD_NS
    if root.tag != w + 'document':
        raise ValueError('unexpected document root')
    content = root.find(w + 'body')
    if content is None:
        raise ValueError('missing document body')
    tables, count = [], 0
    for table in content.findall(w + 'tbl'):
        rows = []
        for row in table.findall(w + 'tr'):
            count += 1
            cells = []
            for cell in row.findall(w + 'tc'):
                # Preserve paragraph/run boundaries without treating merged cells as data.
                paragraphs = []
                for p in cell.findall(w + 'p'):
                    paragraphs.append(''.join(t.text or '' for t in p.iter(w + 't')))
                value = '\n'.join(paragraphs)
                if len(value) > MAX_CELL_TEXT:
                    raise ValueError('cell too large')
                props = cell.find(w + 'tcPr')
                merged = props is not None and any(
                    props.find(w + name) is not None for name in ('gridSpan', 'vMerge', 'hMerge'))
                if cell.find(w + 'tbl') is not None:
                    raise ValueError('nested tables need manual review')
                cells.append(dict(text=value, merged=merged))
            if count > MAX_TABLE_ROWS or len(cells) > MAX_CELLS:
                raise ValueError('table extraction limit exceeded')
            rows.append(cells)
        tables.append(rows)
    return tables


def inspect_docx(url, fetch=download):
    result = dict(url=url, status='待人工复核')
    try:
        host(url, DOMAINS)
        body = fetch(url, DOMAINS)
        result['sha256'] = hashlib.sha256(body).hexdigest()
        result['tables'] = docx_tables(body)
        result['status'] = '仅表格线索' if result['tables'] else '未提取表格'
    except (OSError, ValueError, RuntimeError, NotImplementedError, zipfile.BadZipFile, ET.ParseError) as exc:
        result['status'] = '附件待重查'
        result['reason'] = type(exc).__name__
    return result


def inspect_notice_attachments(details, fetch=download):
    # Restrict extra requests: two DOCX attachments from explicit publication
    # titles, never consultation drafts. Titles alone do not certify final status.
    results = {}
    for url, notice in details.items():
        if notice['consultation'] or not FINAL_NOTICE.match(notice['title']):
            continue
        for link, title in notice.get('attachments', {}).items():
            if len(results) >= 2:
                return results
            if link in results:
                continue
            if (unquote(urlsplit(link).path).lower().endswith('.docx') or
                    title.lower().endswith('.docx')):
                results[link] = dict(inspect_docx(link, fetch), notice_url=url,
                                     notice_title=notice['title'])
    return results


def collect(fetch=download):
    roots = {name: retrieve(url, fetch) for name, url in ROOTS.items()}
    candidates = {}
    for root in roots.values():
        for url, title in root['leads'].items():
            if '参比制剂' in title and urlsplit(url).hostname in DOMAINS:
                candidates.setdefault(url, title)
    # Prefer non-consultation notice leads within the bounded request budget.
    # This is a title-based prioritization, not confirmation of final status.
    ordered = sorted(candidates.items(), key=lambda item: '征求意见' in item[1])
    details = {}
    for url, title in ordered[:6]:
        details[url] = dict(retrieve(url, fetch), title=title,
                            consultation='征求意见' in title)
    return dict(date=datetime.date.today().isoformat(), roots=roots, notices=details,
                attachment_review=inspect_notice_attachments(details, fetch))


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
