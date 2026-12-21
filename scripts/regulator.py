"""Read-only regulatory leads. Review is required before any clinical use."""
import datetime
import hashlib
import json
import re
import time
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


ATTACHMENT = re.compile(r'\.(?:docx?|xlsx?|pdf|zip)url, fetch=download, pause=time.sleep):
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
    return dict(date=datetime.date.today().isoformat(), roots=roots, notices=details)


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
, re.I)


def retrieve(url, fetch=download, pause=time.sleep):
    host(url, DOMAINS)
    for attempt in range(3):
        try:
            body = fetch(url, DOMAINS)
            digest = hashlib.sha256(body).hexdigest()
            parser = Links()
            parser.feed(body.decode('utf-8', errors='replace'))
            leads = {}
            for href, title in parser.items.items():
                link = urljoin(url, href)
                try:
                    host(link, DOMAINS)
                except ValueError:
                    continue
                if re.search('参比制剂|上市|注册|批准|一致性|药品|approval|drug', title, re.I):
                    leads[link] = title[:280]
            status = '可提取线索' if leads else '未取得可解析正文'
            if not leads and not parser.items and re.search(rb'<body[^>]*>\s*</body>', body, re.I):
                status = '空正文或访问验证页'
            return dict(url=url, status=status, sha256=digest, leads=leads, attempts=attempt+1)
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


def collect(fetch=download):
    roots = {name: retrieve(url, fetch) for name, url in ROOTS.items()}
    details = {}
    for root in roots.values():
        for url, title in root['leads'].items():
            if len(details) < 6 and '参比制剂' in title and urlsplit(url).hostname in DOMAINS:
                details[url] = dict(retrieve(url, fetch), title=title,
                                    consultation='征求意见' in title)
    return dict(date=datetime.date.today().isoformat(), roots=roots, notices=details)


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
