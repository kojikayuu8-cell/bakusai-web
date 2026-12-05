#!/usr/bin/env python3
"""爆サイのキーワード収集（差分）。

一覧の ?p=N は requests / curl だと別ページ番号でも同じレスに固定される。
一覧はヘッドレス Chrome で開き、ページごとに先頭レス番号が違うことを確認する。
同じ先頭レスが返った場合は、未取得のレス番号だけ thr_res_show で取る。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.request
from dataclasses import dataclass, field
from datetime import date, datetime, time as dtime
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

try:
    import websocket
except ImportError:  # pragma: no cover
    websocket = None  # type: ignore

DEFAULT_URL = (
    "https://bakusai.com/thr_res/acode=3/ctgid=103/bid=412/"
    "tid=13622254/ttgid=208/p=1/"
)
ROOT = Path(__file__).resolve().parent
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)
STATE_VERSION = 1


def log(msg: str) -> None:
    now = datetime.now().strftime("%H:%M:%S")
    print(f"[{now}] {msg}", file=sys.stderr)


@dataclass
class Post:
    res: int
    dt: datetime | None
    dt_text: str
    body: str
    quotes: list[str] = field(default_factory=list)
    refs: list[int] = field(default_factory=list)
    good: int | None = None
    bad: int | None = None

    def blob(self) -> str:
        return "\n".join([self.body, *self.quotes])


@dataclass
class ListPage:
    title: str
    posts: list[Post]
    prev_url: str | None
    max_page: int
    res_count_title: int | None
    final_url: str = ""


@dataclass(frozen=True)
class ThreadRef:
    acode: str
    ctgid: str
    bid: str
    tid: str
    ttgid: str | None = None

    def canonical(self) -> str:
        return (
            "https://bakusai.com/thr_res/"
            f"acode={self.acode}/ctgid={self.ctgid}/bid={self.bid}/tid={self.tid}/"
        )

    def list_url(self, page: int) -> str:
        bits = [
            f"acode={self.acode}",
            f"ctgid={self.ctgid}",
            f"bid={self.bid}",
            f"tid={self.tid}",
        ]
        if self.ttgid:
            bits.append(f"ttgid={self.ttgid}")
        bits += [f"p={page}", "tp=1"]
        return "https://bakusai.com/thr_res/" + "/".join(bits) + "/"

    def show_url(self, rrid: int) -> str:
        return (
            "https://bakusai.com/thr_res_show/"
            f"acode={self.acode}/ctgid={self.ctgid}/bid={self.bid}/tid={self.tid}/rrid={rrid}/"
        )


class SamePageError(RuntimeError):
    """Two different page numbers returned the same first res id."""


class EndOfPages(RuntimeError):
    """A page past the pager repeated an earlier page. The thread has no further pages."""


class Budget:
    def __init__(self, limit: int | None) -> None:
        self.limit = limit if limit and limit > 0 else None
        self.used = 0

    @property
    def exhausted(self) -> bool:
        return self.limit is not None and self.used >= self.limit

    def add(self, n: int) -> None:
        self.used += n


class Throttle:
    """Pause after each finished request so the next one starts at least delay seconds later."""

    def __init__(self, delay: float) -> None:
        self.delay = max(0.0, delay)
        self._last: float | None = None

    def wait(self) -> None:
        if self._last is not None and self.delay > 0:
            remain = self.delay - (time.monotonic() - self._last)
            if remain > 0:
                log(f"待機 {remain:.1f} 秒")
                time.sleep(remain)

    def done(self) -> None:
        self._last = time.monotonic()


def parse_dt(raw: str) -> tuple[datetime | None, str]:
    text = " ".join((raw or "").split())
    m = re.search(r"(\d{4})/(\d{2})/(\d{2})\s+(\d{2}):(\d{2})", text)
    if not m or m.group(1) == "0000":
        return None, text
    dt = datetime(
        int(m.group(1)),
        int(m.group(2)),
        int(m.group(3)),
        int(m.group(4)),
        int(m.group(5)),
    )
    pretty = (
        f"{m.group(1)}/{m.group(2)}/{m.group(3)} "
        f"{m.group(4)}:{m.group(5)}"
    )
    return dt, pretty


def on_or_after(dt: datetime | None, since: date) -> bool:
    if dt is None:
        return False
    return dt >= datetime.combine(since, dtime.min)


def parse_thread_url(url: str) -> ThreadRef:
    def grab(key: str) -> str | None:
        m = re.search(rf"(?:^|[/?&]){key}=(\d+)", url)
        return m.group(1) if m else None

    acode, ctgid, bid, tid = (
        grab("acode"),
        grab("ctgid"),
        grab("bid"),
        grab("tid"),
    )
    if not all([acode, ctgid, bid, tid]):
        raise ValueError(f"スレURLを解釈できません: {url}")
    return ThreadRef(acode, ctgid, bid, tid, grab("ttgid"))  # type: ignore[arg-type]


def quotes_from_body(body_el: Any) -> list[str]:
    found: list[str] = []
    for el in body_el.select("[data-tipso]"):
        raw = el.get("data-tipso") or ""
        frag = BeautifulSoup(raw, "html.parser")
        for node in frag.select(".res_body"):
            text = node.get_text("\n", strip=True)
            if text:
                found.append(text)
    return found


def refs_from_body(body_el: Any) -> list[int]:
    refs: list[int] = []
    for a in body_el.select("a[href]"):
        m = re.search(r"rrid=(\d+)", a.get("href") or "")
        if m:
            refs.append(int(m.group(1)))
    return refs


def parse_list_html(html: str, final_url: str = "") -> ListPage:
    soup = BeautifulSoup(html, "html.parser")
    title = ""
    headline = soup.select_one("#title_thr [itemprop=headline], strong.thr_status_icon")
    if headline is not None:
        title = (headline.get("content") or headline.get_text(" ", strip=True)).strip()
    if not title:
        meta = soup.select_one("meta[itemprop=headline]")
        if meta is not None:
            title = (meta.get("content") or "").strip()

    res_count = None
    if soup.title:
        m = re.search(r"(\d+)\s*レス", soup.title.get_text(" ", strip=True))
        if m:
            res_count = int(m.group(1))

    posts: list[Post] = []
    for art in soup.select("div.res_list_article"):
        rid = art.get("id") or ""
        m = re.fullmatch(r"res(\d+)", rid)
        if not m:
            numb = art.select_one(".resnumb")
            m = re.search(r"(\d+)", numb.get_text(" ", strip=True) if numb else "")
        if not m:
            continue
        res = int(m.group(1))
        if res <= 0:
            continue
        time_el = art.select_one("[itemprop=commentTime]")
        dt, dt_text = parse_dt(time_el.get_text(" ", strip=True) if time_el else "")
        body_el = art.select_one("div.resbody")
        body = body_el.get_text("\n", strip=True) if body_el else ""
        quotes = quotes_from_body(body_el) if body_el else []
        refs = refs_from_body(body_el) if body_el else []
        good, bad = ratings_from_article(art)
        posts.append(Post(res, dt, dt_text, body, quotes, refs, good, bad))
    posts.sort(key=lambda p: p.res)

    prev_url = None
    mae = soup.select_one("div.sre_mae a[href]")
    if mae is not None and "/tid=" in (mae.get("href") or ""):
        prev_url = urljoin("https://bakusai.com/", mae["href"])

    pages: list[int] = []
    for el in soup.select(".paging_number, .paging_numberlink"):
        t = el.get_text(strip=True)
        if t.isdigit():
            pages.append(int(t))
    max_page = max(pages) if pages else 1
    return ListPage(title, posts, prev_url, max_page, res_count, final_url)


def parse_show_html(html: str) -> Post | None:
    if "アクセスエラー" in html[:8000]:
        return None
    soup = BeautifulSoup(html, "html.parser")
    thr = soup.select_one("span.thr_id a")
    if thr is None:
        return None
    m = re.search(r"(\d+)", thr.get_text(" ", strip=True))
    if not m:
        return None
    res = int(m.group(1))
    if res <= 0:
        return None
    date_el = soup.select_one("[itemprop=datePublished]")
    dt, dt_text = parse_dt(date_el.get_text(" ", strip=True) if date_el else "")
    body_el = soup.select_one("div.resbody")
    body = body_el.get_text("\n", strip=True) if body_el else ""
    quotes = quotes_from_body(body_el) if body_el else []
    refs = refs_from_body(body_el) if body_el else []
    return Post(res, dt, dt_text, body, quotes, refs)


def show_thread_title(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    meta = soup.select_one("meta[itemprop=headline]")
    if meta is not None and meta.get("content"):
        return meta["content"].strip()
    return ""


def page_for_res(max_res: int, per_page: int, res: int) -> int:
    if per_page <= 0:
        return 1
    if res > max_res:
        return 1
    return (max_res - res) // per_page + 1


def expected_bounds(max_res: int, per_page: int, page: int, max_page: int) -> tuple[int, int]:
    hi = max_res - (page - 1) * per_page
    lo = hi - per_page + 1
    if page >= max_page:
        lo = 1
    return max(1, lo), max(1, hi)


def merge_ranges(ranges: list[list[int]]) -> list[list[int]]:
    if not ranges:
        return []
    ordered = sorted((int(a), int(b)) for a, b in ranges if b >= a)
    merged: list[list[int]] = [[ordered[0][0], ordered[0][1]]]
    for a, b in ordered[1:]:
        if a <= merged[-1][1] + 1:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    return merged


def is_covered(ranges: list[list[int]], res: int) -> bool:
    return any(a <= res <= b for a, b in ranges)


def range_fully_covered(ranges: list[list[int]], lo: int, hi: int) -> bool:
    return all(is_covered(ranges, r) for r in range(lo, hi + 1))


def add_coverage(st: dict[str, Any], lo: int, hi: int) -> None:
    ranges = merge_ranges([*(st.get("ranges") or []), [lo, hi]])
    st["ranges"] = ranges
    st["covered_from"] = ranges[0][0]
    st["last_res"] = ranges[-1][1]


def first_missing(ranges: list[list[int]], lo: int, hi: int) -> int | None:
    for res in range(lo, hi + 1):
        if not is_covered(ranges, res):
            return res
    return None


def contiguous_low(ranges: list[list[int]], last_res: int) -> int:
    """Lowest res N such that every res from N through last_res is covered."""
    if last_res <= 0:
        return 1
    for start, end in ranges:
        if start <= last_res <= end:
            return start
    return last_res + 1


def find_chrome(explicit: str | None) -> str:
    if explicit:
        path = Path(explicit)
        if path.is_file():
            return str(path)
        found = shutil.which(explicit)
        if found:
            return found
        raise SystemExit(f"Chrome が見つかりません: {explicit}")
    for cand in (
        "/usr/bin/google-chrome-stable",
        "/opt/google/chrome/chrome",
        "/usr/bin/google-chrome",
    ):
        if Path(cand).is_file():
            return cand
    found = shutil.which("google-chrome") or shutil.which("google-chrome-stable")
    if found:
        return found
    raise SystemExit("Google Chrome が見つかりません。一覧ページの取得に必要です。")


class Browser:
    """One headless Chrome. List pages are read through DevTools."""

    def __init__(self, chrome_path: str) -> None:
        if websocket is None:
            raise SystemExit(
                "websocket-client がありません。pip install -r requirements.txt を実行してください。"
            )
        self.chrome_path = chrome_path
        self.proc: subprocess.Popen[Any] | None = None
        self.ws: Any = None
        self._id = 0
        self.profile: str | None = None
        self.port = 0

    def start(self) -> None:
        sock = __import__("socket").socket()
        sock.bind(("127.0.0.1", 0))
        self.port = sock.getsockname()[1]
        sock.close()
        self.profile = tempfile.mkdtemp(prefix="bakusai-chrome-")
        cmd = [
            self.chrome_path,
            "--headless=new",
            "--no-sandbox",
            "--disable-gpu",
            "--disable-dev-shm-usage",
            "--disable-extensions",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-background-networking",
            "--remote-allow-origins=*",
            f"--remote-debugging-port={self.port}",
            f"--user-data-dir={self.profile}",
            "about:blank",
        ]
        self.proc = subprocess.Popen(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        deadline = time.time() + 25
        last_err: Exception | None = None
        while time.time() < deadline:
            if self.proc.poll() is not None:
                raise RuntimeError("Chrome が起動直後に終了しました")
            try:
                with urllib.request.urlopen(
                    f"http://127.0.0.1:{self.port}/json/version", timeout=1
                ) as resp:
                    json.load(resp)
                break
            except Exception as exc:  # noqa: BLE001
                last_err = exc
                time.sleep(0.2)
        else:
            raise RuntimeError(f"Chrome DevTools に接続できません: {last_err}")

        tabs = self._tabs()
        page = next((t for t in tabs if t.get("type") == "page" and t.get("webSocketDebuggerUrl")), None)
        if page is None:
            raise RuntimeError("Chrome のページターゲットがありません")
        self.ws = websocket.create_connection(
            page["webSocketDebuggerUrl"],
            timeout=45,
            suppress_origin=True,
        )
        self._call("Page.enable")
        self._call("Runtime.enable")

    def _tabs(self) -> list[dict[str, Any]]:
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/json/list", timeout=5) as resp:
            data = json.load(resp)
        return data if isinstance(data, list) else []

    def close(self) -> None:
        if self.ws is not None:
            try:
                self.ws.close()
            except Exception:  # noqa: BLE001
                pass
            self.ws = None
        if self.proc is not None and self.proc.poll() is None:
            try:
                os.killpg(self.proc.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(self.proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
        if self.profile:
            shutil.rmtree(self.profile, ignore_errors=True)
            self.profile = None

    def _call(self, method: str, params: dict[str, Any] | None = None, timeout: float = 45) -> Any:
        if self.ws is None:
            raise RuntimeError("Chrome が起動していません")
        self._id += 1
        mid = self._id
        self.ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
        deadline = time.time() + timeout
        while time.time() < deadline:
            self.ws.settimeout(max(0.2, deadline - time.time()))
            raw = self.ws.recv()
            if isinstance(raw, bytes):
                raw = raw.decode("utf-8", "replace")
            msg = json.loads(raw)
            if msg.get("id") != mid:
                continue
            if "error" in msg:
                raise RuntimeError(f"CDP {method}: {msg['error']}")
            return msg.get("result")
        raise TimeoutError(method)

    def _eval(self, expression: str) -> Any:
        result = self._call(
            "Runtime.evaluate",
            {"expression": expression, "returnByValue": True},
            timeout=60,
        )
        if result.get("exceptionDetails"):
            detail = result["exceptionDetails"]
            raise RuntimeError(str(detail)[:400])
        return result.get("result", {}).get("value")

    def get_html(self, url: str, timeout: float = 30) -> str:
        self._call("Page.navigate", {"url": url}, timeout=20)
        deadline = time.time() + timeout
        last: dict[str, Any] | None = None
        while time.time() < deadline:
            raw = self._eval(
                """(() => JSON.stringify({
                  href: location.href,
                  ready: document.readyState,
                  title: document.title || '',
                  n: document.querySelectorAll('div.res_list_article').length
                }))()"""
            )
            last = json.loads(raw) if isinstance(raw, str) else None
            if not last:
                time.sleep(0.25)
                continue
            title = last.get("title") or ""
            if last.get("n", 0) > 0 and last.get("ready") in ("interactive", "complete"):
                break
            if last.get("ready") == "complete" and (
                "アクセスエラー" in title or "ika" in title.lower()
            ):
                break
            time.sleep(0.25)
        else:
            raise TimeoutError(f"一覧が読み込めません: {url} last={last}")
        length = int(self._eval("document.documentElement.outerHTML.length") or 0)
        parts: list[str] = []
        step = 180_000
        for start in range(0, length, step):
            chunk = self._eval(
                f"document.documentElement.outerHTML.slice({start}, {start + step})"
            )
            if not isinstance(chunk, str):
                raise RuntimeError("HTML の切り出しに失敗しました")
            parts.append(chunk)
        return "".join(parts)

    def __enter__(self) -> Browser:
        self.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


class Client:
    def __init__(self, delay: float, browser: Browser) -> None:
        self.browser = browser
        self.throttle = Throttle(delay)
        self.session = requests.Session()
        self.session.headers.update(
            {"User-Agent": UA, "Accept-Language": "ja,en;q=0.8"}
        )
        self.first_res: dict[tuple[str, int], int] = {}

    def fetch_list(self, ref: ThreadRef, page: int) -> ListPage:
        url = ref.list_url(page)
        self.throttle.wait()
        log(f"GET list p={page} {url}")
        try:
            html = self.browser.get_html(url)
        finally:
            self.throttle.done()
        parsed = parse_list_html(html, url)
        if not parsed.posts:
            raise RuntimeError(f"一覧にレスがありません: {url}")
        first = parsed.posts[0].res
        for (tid, other), seen in self.first_res.items():
            if tid != ref.tid or other == page or seen != first:
                continue
            # Inside the pager, identical first ids mean p= was ignored.
            # Past the pager, the site is clamping to the last real page.
            if page <= parsed.max_page and other <= parsed.max_page:
                raise SamePageError(
                    f"p={page} と p={other} の先頭レスがどちらも #{first} です。"
                    "一覧ページ番号が無視されているため個別レス取得に切り替えます。"
                )
            raise EndOfPages(f"p={page} は p={other} と同じ先頭レス #{first}（末尾）")
        self.first_res[(ref.tid, page)] = first
        head = parsed.posts[0]
        log(
            f"  p={page} レス {parsed.posts[0].res}-{parsed.posts[-1].res} "
            f"先頭 {head.dt_text} {head.body.splitlines()[0][:40] if head.body else ''}"
        )
        return parsed

    def fetch_show(self, ref: ThreadRef, rrid: int) -> Post | None:
        url = ref.show_url(rrid)
        self.throttle.wait()
        log(f"GET show rrid={rrid} {url}")
        try:
            resp = self.session.get(url, timeout=30)
            resp.raise_for_status()
        except requests.RequestException as exc:
            raise RuntimeError(f"個別レスの取得に失敗しました: {url} {exc}") from exc
        finally:
            self.throttle.done()
        resp.encoding = "utf-8"
        post = parse_show_html(resp.text)
        if post is None:
            log(f"  rrid={rrid} は存在しません")
            return None
        if post.res != rrid:
            raise SamePageError(
                f"rrid={rrid} の応答がレス #{post.res} でした。"
                "同じレスの繰り返しなので中止します。"
            )
        return post


def fresh_state(keyword: str, since: str) -> dict[str, Any]:
    return {
        "version": STATE_VERSION,
        "keyword": keyword,
        "since": since,
        "chain_complete": False,
        "list_pagination_ok": True,
        "saved_keys": [],
        "threads": {},
    }


def load_state(path: Path, keyword: str, since: str, reset: bool) -> dict[str, Any]:
    if reset and path.exists():
        path.unlink()
    if not path.exists():
        return fresh_state(keyword, since)
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("version") != STATE_VERSION:
        raise SystemExit(
            f"{path} は未対応の形式です。削除するか --reset を指定してください。"
        )
    if data.get("keyword") != keyword or data.get("since") != since:
        raise SystemExit(
            "state.json の keyword/since が引数と違います。"
            "保存していない本文は再判定できないため、別の --state を使うか --reset してください。\n"
            f"  state: keyword={data.get('keyword')!r} since={data.get('since')!r}\n"
            f"  args:  keyword={keyword!r} since={since!r}"
        )
    data.setdefault("threads", {})
    data.setdefault("saved_keys", [])
    data.setdefault("chain_complete", False)
    data.setdefault("list_pagination_ok", True)
    return data


def save_state(path: Path, state: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def keys_in_output(path: Path) -> set[str]:
    keys: set[str] = set()
    if not path.exists():
        return keys
    res_no: int | None = None
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("レス番号:"):
            try:
                res_no = int(line.split(":", 1)[1].strip())
            except ValueError:
                res_no = None
        elif line.startswith("スレッドURL:") and res_no is not None:
            m = re.search(r"tid=(\d+)", line)
            if m:
                keys.add(f"{m.group(1)}:{res_no}")
            res_no = None
    return keys


def ensure_header(path: Path, keyword: str, since: str) -> None:
    if path.exists() and path.stat().st_size > 0:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f"# keyword: {keyword}\n# since: {since}\n# collect.py\n\n",
        encoding="utf-8",
    )


def parse_counter_text(raw: str) -> int | None:
    text = (raw or "").strip()
    if not text or text == "?":
        return None
    if text.isdigit():
        return int(text)
    return None


def ratings_from_article(art: Any) -> tuple[int | None, int | None]:
    """一覧 HTML の good_counter/bad_counter。多くは未ログインで ? のまま。"""
    box = art.select_one(".rating_good_bad.good_bad_Res") if art else None
    if box is None:
        return None, None
    good_el = box.select_one(".good_counter")
    bad_el = box.select_one(".bad_counter")
    return (
        parse_counter_text(good_el.get_text(strip=True) if good_el else ""),
        parse_counter_text(bad_el.get_text(strip=True) if bad_el else ""),
    )


def fetch_rating_list(
    session: requests.Session,
    pairs: list[tuple[str, int]],
) -> dict[tuple[str, int], tuple[int, int]]:
    """POST /rating_list/ — HTML が ? でも API は数値を返す（未ログイン可）。"""
    out: dict[tuple[str, int], tuple[int, int]] = {}
    if not pairs:
        return out
    form: list[tuple[str, str]] = []
    for i, (tid, rrid) in enumerate(pairs[:40]):
        form.append((f"list[{i}][tid]", str(tid)))
        form.append((f"list[{i}][rrid]", str(rrid)))
    try:
        # cookie が無いと 403 になることがあるので軽く暖める
        if not session.cookies:
            session.get(
                "https://bakusai.com/",
                headers={"User-Agent": UA},
                timeout=40,
            )
        resp = session.post(
            "https://bakusai.com/rating_list/",
            data=form,
            headers={
                "User-Agent": UA,
                "Origin": "https://bakusai.com",
                "Referer": "https://bakusai.com/",
                "X-Requested-With": "XMLHttpRequest",
            },
            timeout=40,
        )
        resp.raise_for_status()
        rows = resp.json()
    except Exception as exc:  # noqa: BLE001
        log(f"rating_list 失敗: {exc}")
        return out
    if not isinstance(rows, list):
        return out
    for row in rows:
        try:
            tid = str(row.get("tid") or "")
            rrid = int(row.get("rrid"))
            good = int(row.get("1", {}).get("count") or 0)
            bad = int(row.get("2", {}).get("count") or 0)
        except (TypeError, ValueError):
            continue
        out[(tid, rrid)] = (good, bad)
    return out


def format_hit(post: Post, title: str, url: str) -> str:
    lines = [
        "=" * 50,
        f"レス番号: {post.res}",
        f"投稿日時: {post.dt_text}",
        f"スレッドタイトル: {title}",
        f"スレッドURL: {url}",
    ]
    if post.good is not None:
        lines.append(f"高評価: {post.good}")
    if post.bad is not None:
        lines.append(f"悪評: {post.bad}")
    lines += [
        "本文:",
        post.body.strip() or "（本文なし）",
    ]
    quotes = [q.strip() for q in post.quotes if q.strip()]
    if quotes:
        lines.append("引用:")
        lines.append("\n---\n".join(quotes))
    lines.append("")
    return "\n".join(lines) + "\n"


def blank_thread(ref: ThreadRef) -> dict[str, Any]:
    return {
        "title": "",
        "url": ref.canonical(),
        "acode": ref.acode,
        "ctgid": ref.ctgid,
        "bid": ref.bid,
        "ttgid": ref.ttgid,
        "last_res": 0,
        "covered_from": 0,
        "ranges": [],
        "history_done": False,
        "stopped_for_since": False,
        "prev_tid": None,
        "prev_url": None,
        "per_page": 0,
    }


def thread_state(state: dict[str, Any], ref: ThreadRef) -> dict[str, Any]:
    threads = state["threads"]
    st = threads.get(ref.tid)
    if st is None:
        st = blank_thread(ref)
        threads[ref.tid] = st
    if ref.ttgid and not st.get("ttgid"):
        st["ttgid"] = ref.ttgid
    return st


def ref_from_state(st: dict[str, Any]) -> ThreadRef | None:
    prev = st.get("prev_url")
    if not prev:
        return None
    try:
        return parse_thread_url(prev)
    except ValueError:
        return None


class Collector:
    def __init__(
        self,
        client: Client,
        state: dict[str, Any],
        state_path: Path,
        output: Path,
        keyword: str,
        since: date,
        budget: Budget,
    ) -> None:
        self.client = client
        self.state = state
        self.state_path = state_path
        self.output = output
        self.keyword = keyword
        self.since = since
        self.budget = budget
        self.seen: set[str] = set(state.get("saved_keys") or [])
        self.seen.update(keys_in_output(output))
        self.hits = 0
        self.examined = 0
        self._quote_cache: dict[tuple[str, int], str] = {}

    def persist(self) -> None:
        self.state["saved_keys"] = sorted(self.seen)
        save_state(self.state_path, self.state)

    def matches(self, post: Post) -> bool:
        if self.keyword in post.body:
            return True
        return any(self.keyword in q for q in post.quotes)

    def fill_quotes_from_show(self, ref: ThreadRef, post: Post) -> None:
        if self.matches(post) or not post.refs:
            return
        for rrid in post.refs[:5]:
            if rrid == post.res:
                continue
            key = (ref.tid, rrid)
            if key not in self._quote_cache:
                try:
                    quoted = self.client.fetch_show(ref, rrid)
                except SamePageError:
                    raise
                except RuntimeError as exc:
                    log(f"[warn] 引用先 #{rrid} を取れません: {exc}")
                    self._quote_cache[key] = ""
                    continue
                self._quote_cache[key] = quoted.body if quoted else ""
            text = self._quote_cache[key]
            if text:
                post.quotes.append(text)

    def attach_ratings(self, ref: ThreadRef, post: Post) -> None:
        """HTML が ? のとき /rating_list/ で数値を補完する。"""
        if post.good is not None and post.bad is not None:
            return
        got = fetch_rating_list(self.client.session, [(ref.tid, post.res)])
        pair = got.get((ref.tid, post.res))
        if not pair:
            return
        post.good, post.bad = pair

    def save_post(self, ref: ThreadRef, st: dict[str, Any], post: Post, via_show: bool) -> None:
        key = f"{ref.tid}:{post.res}"
        self.examined += 1
        if via_show:
            self.fill_quotes_from_show(ref, post)
        if not on_or_after(post.dt, self.since):
            return
        if not self.matches(post):
            return
        if key in self.seen:
            return
        self.attach_ratings(ref, post)
        ensure_header(self.output, self.keyword, self.since.isoformat())
        with self.output.open("a", encoding="utf-8") as fh:
            fh.write(format_hit(post, st.get("title") or "", st.get("url") or ref.canonical()))
            fh.flush()
        self.seen.add(key)
        self.hits += 1
        rating = ""
        if post.good is not None or post.bad is not None:
            rating = f" Good={post.good} Bad={post.bad}"
        log(
            f"一致 #{post.res} {post.dt_text}{rating} "
            f"{post.body.splitlines()[0][:40] if post.body else '(引用)'}"
        )
        self.persist()

    def consume_posts(self, ref: ThreadRef, st: dict[str, Any], posts: list[Post], via_show: bool) -> bool:
        """Record posts. Return True if this batch reached a post older than --since."""
        if not posts:
            return False
        fresh = [p for p in posts if not is_covered(st.get("ranges") or [], p.res)]
        self.budget.add(len(fresh))
        for post in posts:
            if is_covered(st.get("ranges") or [], post.res):
                continue
            self.save_post(ref, st, post, via_show=via_show)
        add_coverage(st, min(p.res for p in posts), max(p.res for p in posts))
        self.persist()
        oldest = min(posts, key=lambda p: p.res)
        return bool(oldest.dt and oldest.dt < datetime.combine(self.since, dtime.min))

    def note_prev(self, st: dict[str, Any], prev_url: str | None) -> None:
        st["prev_url"] = prev_url
        if not prev_url:
            st["prev_tid"] = None
            return
        try:
            prev = parse_thread_url(prev_url)
        except ValueError:
            st["prev_tid"] = None
            return
        st["prev_tid"] = prev.tid

    def scan_list(self, ref: ThreadRef, st: dict[str, Any], check_new: bool) -> None:
        if st.get("history_done") and not check_new:
            log(f"走査済みスレをスキップ tid={ref.tid}")
            return
        prev_last = int(st.get("last_res") or 0)
        first = self.client.fetch_list(ref, 1)
        if first.title:
            st["title"] = first.title
        st["url"] = ref.canonical()
        self.note_prev(st, first.prev_url)
        if not first.posts:
            return
        per_page = len(first.posts)
        # A short first page is the whole thread. A full first page is the page size.
        if first.max_page > 1:
            st["per_page"] = per_page
        elif int(st.get("per_page") or 0) > per_page:
            per_page = int(st["per_page"])
        else:
            st["per_page"] = per_page
        max_res = max(p.res for p in first.posts)
        max_page = max(first.max_page, 1)
        cutoff = self.consume_posts(ref, st, first.posts, via_show=False)
        fetched = {1}

        def mark_done(stopped_for_since: bool, reason: str) -> None:
            st["history_done"] = True
            st["stopped_for_since"] = stopped_for_since
            self.persist()
            log(reason)

        if cutoff:
            mark_done(True, f"tid={ref.tid} は {self.since.isoformat()} より古いレスに到達")
        elif max_page == 1:
            mark_done(False, f"tid={ref.tid} は最終ページまで走査")

        self._fill_new_tail(ref, st, max_res, per_page, max_page, fetched, prev_last)
        if st.get("history_done"):
            return

        guard = 0
        while not st.get("history_done") and not self.budget.exhausted and guard < max_page + 2:
            guard += 1
            ranges = st.get("ranges") or []
            low = contiguous_low(ranges, int(st.get("last_res") or 0))
            if low <= 1:
                mark_done(False, f"tid={ref.tid} はレス 1 まで走査")
                break
            before = low
            target = low - 1
            page = page_for_res(max_res, per_page, target)
            page = min(max(1, page), max_page)
            if page in fetched:
                page = max(fetched) + 1
                if page > max_page:
                    mark_done(False, f"tid={ref.tid} は最終ページまで走査")
                    break
            try:
                parsed = self.client.fetch_list(ref, page)
            except EndOfPages as exc:
                log(str(exc))
                mark_done(False, f"tid={ref.tid} は最終ページまで走査")
                break
            fetched.add(page)
            if parsed.title and not st.get("title"):
                st["title"] = parsed.title
            page_cutoff = self.consume_posts(ref, st, parsed.posts, via_show=False)
            after = contiguous_low(st.get("ranges") or [], int(st.get("last_res") or 0))
            if after >= before and int(st.get("last_res") or 0) <= max(prev_last, max_res):
                log(f"[warn] tid={ref.tid} p={page} で走査範囲が古い方へ伸びませんでした")
                break
            if page_cutoff:
                mark_done(True, f"tid={ref.tid} は {self.since.isoformat()} より古いレスに到達")
                break
            if page >= max_page:
                mark_done(False, f"tid={ref.tid} は最終ページまで走査")
                break

    def _fill_new_tail(
        self,
        ref: ThreadRef,
        st: dict[str, Any],
        max_res: int,
        per_page: int,
        max_page: int,
        fetched: set[int],
        prev_last: int,
    ) -> None:
        """Cover res numbers newer than the saved checkpoint. Do not walk older history."""
        if prev_last <= 0:
            return
        if max_res <= prev_last:
            log(f"新しいレスはありません tid={ref.tid} last_res={st.get('last_res')}")
            return
        guard = 0
        while not self.budget.exhausted and guard < max_page + 2:
            guard += 1
            missing = first_missing(st.get("ranges") or [], prev_last + 1, max_res)
            if missing is None:
                log(f"新しいレスを反映 tid={ref.tid} last_res={st.get('last_res')}")
                return
            page = min(max(1, page_for_res(max_res, per_page, missing)), max_page)
            if page in fetched:
                add_coverage(st, missing, missing)
                self.persist()
                continue
            try:
                parsed = self.client.fetch_list(ref, page)
            except EndOfPages as exc:
                log(str(exc))
                return
            fetched.add(page)
            self.consume_posts(ref, st, parsed.posts, via_show=False)

    def scan_rrid(self, ref: ThreadRef, st: dict[str, Any], check_new: bool) -> None:
        if st.get("history_done") and not check_new:
            log(f"走査済みスレをスキップ tid={ref.tid}")
            return
        # One list fetch still supplies the title, 前スレ, and the highest id,
        # even when every p=N is the same page.
        try:
            meta = self.client.fetch_list(ref, 1)
        except SamePageError:
            meta = None
        if meta is not None:
            if meta.title:
                st["title"] = meta.title
            st["url"] = ref.canonical()
            self.note_prev(st, meta.prev_url)
            if meta.posts:
                self.consume_posts(ref, st, meta.posts, via_show=False)
                if min(meta.posts, key=lambda p: p.res).dt and min(
                    meta.posts, key=lambda p: p.res
                ).dt < datetime.combine(self.since, dtime.min):  # type: ignore[operator]
                    # Only the stuck page was seen; do not treat that as the since cutoff
                    # unless those posts are actually the oldest in the thread.
                    pass
        hi = int(st.get("last_res") or 0)
        if meta and meta.posts:
            hi = max(hi, max(p.res for p in meta.posts))
        if meta and meta.res_count_title:
            hi = max(hi, meta.res_count_title)
        prev_last = hi
        # Upward: new ids above the previous checkpoint. last_res may already
        # include the stuck page, so start from the top of coverage.
        start = int(st.get("last_res") or 0) + 1
        misses = 0
        rrid = start
        ceiling = max(hi + 5, start)
        while rrid <= ceiling and not self.budget.exhausted:
            if is_covered(st.get("ranges") or [], rrid):
                rrid += 1
                misses = 0
                continue
            post = self.client.fetch_show(ref, rrid)
            if post is None:
                misses += 1
                if misses >= 3 and rrid > hi:
                    break
                if misses >= 3 and int(st.get("last_res") or 0) >= hi and rrid > int(st.get("last_res") or 0):
                    break
                rrid += 1
                continue
            misses = 0
            hi = max(hi, post.res)
            ceiling = max(ceiling, hi)
            cutoff = self.consume_posts(ref, st, [post], via_show=True)
            if cutoff and rrid == min(p for p in [post.res]):
                # Descending scan handles the since cutoff. Upward is only the new tail.
                pass
            rrid += 1
            if int(st.get("last_res") or 0) > prev_last:
                prev_last = int(st["last_res"])

        if st.get("history_done") or self.budget.exhausted:
            if int(st.get("last_res") or 0) >= hi:
                log(f"個別レス差分 tid={ref.tid} last_res={st.get('last_res')}")
            return

        rrid = int(st.get("covered_from") or 1) - 1
        while rrid >= 1 and not self.budget.exhausted and not st.get("history_done"):
            if is_covered(st.get("ranges") or [], rrid):
                rrid -= 1
                continue
            post = self.client.fetch_show(ref, rrid)
            if post is None:
                add_coverage(st, rrid, rrid)
                self.persist()
                rrid -= 1
                continue
            cutoff = self.consume_posts(ref, st, [post], via_show=True)
            if cutoff:
                st["history_done"] = True
                st["stopped_for_since"] = True
                self.persist()
                log(f"tid={ref.tid} は {self.since.isoformat()} より古いレスに到達")
                return
            rrid -= 1
        if rrid < 1:
            st["history_done"] = True
            st["stopped_for_since"] = False
            self.persist()


def walk(
    collector: Collector,
    start: ThreadRef,
    latest_only: bool,
    max_threads: int | None,
) -> None:
    ref: ThreadRef | None = start
    seen: set[str] = set()
    is_head = True
    while ref is not None:
        if ref.tid in seen:
            log(f"前スレがループしたので停止 tid={ref.tid}")
            collector.state["chain_complete"] = True
            break
        seen.add(ref.tid)
        if max_threads is not None and len(seen) > max_threads:
            log(f"max-threads={max_threads} に達したので停止")
            break
        st = thread_state(collector.state, ref)
        done = bool(st.get("history_done"))
        if done and not is_head:
            if st.get("stopped_for_since") or not st.get("prev_tid"):
                collector.state["chain_complete"] = True
                collector.persist()
                break
            log(f"完了済みの古いスレは開かない tid={ref.tid}")
            ref = ref_from_state(st)
            continue
        try:
            if collector.state.get("list_pagination_ok", True):
                try:
                    collector.scan_list(ref, st, check_new=is_head or not done)
                except SamePageError as exc:
                    log(str(exc))
                    collector.state["list_pagination_ok"] = False
                    collector.persist()
                    collector.scan_rrid(ref, st, check_new=is_head or not done)
            else:
                collector.scan_rrid(ref, st, check_new=is_head or not done)
        except SamePageError as exc:
            log(str(exc))
            raise SystemExit(
                "同じレスが繰り返し返されたため、重複を書かずに停止しました。"
            ) from exc
        is_head = False
        collector.persist()
        if collector.budget.exhausted:
            log("max-new に達したので、続きは次回の実行で取ります")
            break
        if latest_only:
            log("latest-only のため前スレへは進みません")
            break
        st = collector.state["threads"][ref.tid]
        if not st.get("history_done"):
            log(f"tid={ref.tid} はまだ最後まで見ていないので、次回ここから続けます")
            break
        if st.get("stopped_for_since") or not st.get("prev_tid"):
            collector.state["chain_complete"] = True
            collector.persist()
            log("前スレ連鎖は --since まで完了")
            break
        nxt = ref_from_state(st)
        prev_st = collector.state["threads"].get(st.get("prev_tid") or "")
        if collector.state.get("chain_complete") and prev_st and prev_st.get("history_done"):
            log(f"古いスレ tid={st.get('prev_tid')} は走査済み")
            break
        ref = nxt


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="爆サイのキーワードを差分収集します")
    p.add_argument("--url", default=DEFAULT_URL, help="起点スレのURL")
    p.add_argument("--keyword", default="ミレ", help="本文または引用に含まれる文字列")
    p.add_argument("--since", default="2024-01-01", help="この日付以降 (YYYY-MM-DD)")
    p.add_argument("--delay", type=float, default=3.0, help="リクエスト間隔（秒）")
    p.add_argument("--output", default=str(ROOT / "result_mire.txt"), help="追記する結果ファイル")
    p.add_argument("--state", default=str(ROOT / "state.json"), help="差分の状態ファイル")
    p.add_argument("--max-new", type=int, default=0, help="この実行で新たに調べるレス数の上限。0 は無制限")
    p.add_argument("--max-threads", type=int, default=None, help="辿るスレ数の上限")
    p.add_argument("--latest-only", action="store_true", help="前スレへ遡らない")
    p.add_argument("--reset", action="store_true", help="state.json を破棄して取り直す")
    p.add_argument("--chrome", default=None, help="Chrome 実行ファイル")
    args = p.parse_args()
    if args.delay < 0:
        p.error("--delay は 0 以上")
    if not args.keyword:
        p.error("--keyword が空です")
    return args


def main() -> int:
    args = parse_args()
    try:
        since = datetime.strptime(args.since, "%Y-%m-%d").date()
    except ValueError:
        print(f"[error] --since は YYYY-MM-DD です: {args.since}", file=sys.stderr)
        return 2
    try:
        start = parse_thread_url(args.url)
    except ValueError as exc:
        print(f"[error] {exc}", file=sys.stderr)
        return 2

    output = Path(args.output)
    state_path = Path(args.state)
    state = load_state(state_path, args.keyword, since.isoformat(), args.reset)
    chrome = find_chrome(args.chrome)
    budget = Budget(args.max_new)
    browser = Browser(chrome)
    hits = 0
    try:
        browser.start()
        client = Client(args.delay, browser)
        collector = Collector(client, state, state_path, output, args.keyword, since, budget)
        walk(collector, start, args.latest_only, args.max_threads)
        hits = collector.hits
    finally:
        browser.close()
        save_state(state_path, state)

    print(f"新規一致: {hits}")
    print(f"出力: {output}")
    print(f"状態: {state_path}")
    print(f"chain_complete: {state.get('chain_complete')}")
    for tid, st in state.get("threads", {}).items():
        print(
            f"thread {tid} last_res={st.get('last_res')} "
            f"covered_from={st.get('covered_from')} "
            f"history_done={st.get('history_done')} "
            f"stopped_for_since={st.get('stopped_for_since')} "
            f"prev={st.get('prev_tid')}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
