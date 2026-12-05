#!/usr/bin/env python3
"""Bakusai keyword collector (delta mode).

Uses thr_res_show by rrid for post content (list pagination via thr_res
redirects all p=N to the same page, so we never paginate lists with requests).
Discovers 前スレ from a single list-page fetch per thread.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from datetime import date, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

DEFAULT_URL = (
    "https://bakusai.com/thr_res/acode=3/ctgid=103/bid=412/"
    "tid=13622254/ttgid=208/p=1/"
)
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/122.0.0.0 Safari/537.36"
)

TID_RE = re.compile(r"/tid=(\d+)/")
RRID_RE = re.compile(r"/rrid=(\d+)/")
RES_COUNT_RE = re.compile(r"(\d+)\s*レス")
SHOW_PATH = (
    "https://bakusai.com/thr_res_show/acode={acode}/ctgid={ctgid}/"
    "bid={bid}/tid={tid}/rrid={rrid}/"
)
PATH_PARAMS_RE = re.compile(
    r"acode=(?P<acode>\d+)/ctgid=(?P<ctgid>\d+)/bid=(?P<bid>\d+)/tid=(?P<tid>\d+)"
)


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Bakusai keyword collector (delta)")
    p.add_argument("--url", default=DEFAULT_URL, help="list page entry URL")
    p.add_argument("--keyword", default="ミレ", help="keyword to match")
    p.add_argument("--since", default="2024-01-01", help="YYYY-MM-DD lower bound")
    p.add_argument("--delay", type=float, default=3.0, help="seconds between requests")
    p.add_argument("--output", default="result_mire.txt", help="output file")
    p.add_argument("--state", default="state.json", help="delta state file")
    p.add_argument(
        "--max-threads",
        type=int,
        default=None,
        help="optional cap on threads walked (smoke)",
    )
    return p.parse_args()


def make_session() -> requests.Session:
    s = requests.Session()
    s.headers.update({"User-Agent": UA, "Accept-Language": "ja,en;q=0.8"})
    return s


def extract_path_params(url: str) -> dict[str, str]:
    m = PATH_PARAMS_RE.search(url)
    if not m:
        raise ValueError(f"cannot parse board params from URL: {url}")
    return m.groupdict()


def load_state(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"threads": {}}
    with path.open(encoding="utf-8") as f:
        data = json.load(f)
    if "threads" not in data:
        data["threads"] = {}
    return data


def save_state(path: Path, state: dict[str, Any]) -> None:
    with path.open("w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)


def load_seen(output: Path) -> set[str]:
    seen: set[str] = set()
    if not output.exists():
        return seen
    key_re = re.compile(r"^#tid=(\d+)\s+rrid=(\d+)\b")
    with output.open(encoding="utf-8") as f:
        for line in f:
            m = key_re.match(line.strip())
            if m:
                seen.add(f"{m.group(1)}:{m.group(2)}")
    return seen


def sleep_delay(delay: float) -> None:
    if delay > 0:
        time.sleep(delay)


def fetch_html(session: requests.Session, url: str, delay: float) -> str:
    sleep_delay(delay)
    r = session.get(url, timeout=30)
    r.raise_for_status()
    r.encoding = r.apparent_encoding or "utf-8"
    return r.text


def parse_list_page(html: str, base_url: str) -> dict[str, Any]:
    soup = BeautifulSoup(html, "html.parser")
    title = ""
    if soup.title and soup.title.string:
        title = soup.title.string.strip()
    h1 = soup.find("h1")
    if h1:
        title = h1.get_text(strip=True) or title

    text = soup.get_text(" ", strip=True)
    total_res = None
    m = RES_COUNT_RE.search(text)
    if m:
        total_res = int(m.group(1))

    prev_href = None
    # Markup: <div class="sre_mae"><span>前スレ</span> <a href="/thr_res/.../tid=...">
    mae = soup.select_one("div.sre_mae a[href]")
    if mae is not None:
        prev_href = urljoin(base_url, mae["href"])
    if prev_href is None:
        for node in soup.find_all(string=re.compile("前スレ")):
            parent = node.parent
            if parent is None:
                continue
            a = parent.find_next("a", href=True)
            if a and "/tid=" in a["href"]:
                prev_href = urljoin(base_url, a["href"])
                break
            box = parent.find_parent("div")
            if box:
                a = box.find("a", href=True)
                if a and "/tid=" in a["href"]:
                    prev_href = urljoin(base_url, a["href"])
                    break
    if prev_href is None:
        for a in soup.find_all("a", href=True):
            if "前スレ" in a.get_text(" ", strip=True):
                prev_href = urljoin(base_url, a["href"])
                break

    return {"title": title, "total_res": total_res, "prev_url": prev_href}


def parse_show_page(html: str) -> dict[str, Any] | None:
    soup = BeautifulSoup(html, "html.parser")
    # Res number: #N somewhere near the post
    rrid = None
    for node in soup.find_all(string=re.compile(r"^#?\d+$")):
        t = str(node).strip().lstrip("#")
        if t.isdigit():
            rrid = int(t)
            break
    if rrid is None:
        m = re.search(r"#(\d+)", soup.get_text(" ", strip=True))
        if m:
            rrid = int(m.group(1))

    date_el = soup.find(attrs={"itemprop": "datePublished"})
    published = None
    if date_el is not None:
        raw = date_el.get("content") or date_el.get_text(strip=True)
        published = parse_date(raw)

    body_el = soup.select_one("div.resbody")
    body = body_el.get_text("\n", strip=True) if body_el else ""

    # Quote text often inside resbody as blockquote / q / .quote
    quote_parts: list[str] = []
    if body_el:
        for q in body_el.select("blockquote, q, .quote, .resquote"):
            quote_parts.append(q.get_text("\n", strip=True))
    quote = "\n".join(quote_parts)

    if rrid is None and not body:
        return None
    return {
        "rrid": rrid,
        "published": published,
        "body": body,
        "quote": quote,
        "text": f"{body}\n{quote}".strip(),
    }


def parse_date(raw: str) -> date | None:
    if not raw:
        return None
    raw = raw.strip()
    m = re.search(r"(\d{4})[/-](\d{1,2})[/-](\d{1,2})", raw)
    if m:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(raw[:19], fmt).date()
        except ValueError:
            continue
    return None


def show_url(params: dict[str, str], tid: str, rrid: int) -> str:
    return SHOW_PATH.format(
        acode=params["acode"],
        ctgid=params["ctgid"],
        bid=params["bid"],
        tid=tid,
        rrid=rrid,
    )


def list_url_for_tid(params: dict[str, str], tid: str) -> str:
    return (
        f"https://bakusai.com/thr_res/acode={params['acode']}/ctgid={params['ctgid']}/"
        f"bid={params['bid']}/tid={tid}/p=1/"
    )


def keyword_match(text: str, keyword: str) -> bool:
    return keyword in text if keyword else False


def append_match(
    output: Path,
    seen: set[str],
    tid: str,
    rrid: int,
    published: date | None,
    title: str,
    body: str,
    keyword: str,
) -> bool:
    key = f"{tid}:{rrid}"
    if key in seen:
        return False
    seen.add(key)
    pub = published.isoformat() if published else "?"
    block = (
        f"#tid={tid} rrid={rrid} date={pub} keyword={keyword}\n"
        f"title: {title}\n"
        f"{body}\n"
        f"{'-' * 40}\n"
    )
    with output.open("a", encoding="utf-8") as f:
        f.write(block)
    return True


def scan_thread(
    session: requests.Session,
    params: dict[str, str],
    tid: str,
    title: str,
    total_res: int | None,
    keyword: str,
    since: date,
    delay: float,
    state: dict[str, Any],
    output: Path,
    seen: set[str],
) -> dict[str, Any]:
    threads = state["threads"]
    st = threads.get(tid, {"last_scanned_rrid": 0, "done_to_since": False})
    last = int(st.get("last_scanned_rrid") or 0)
    done = bool(st.get("done_to_since"))

    # Determine scan range: only rrid > last for known threads
    start_rrid = last + 1
    if total_res is None:
        # probe a high-ish number; fall back to scanning until 404-ish empty
        end_rrid = max(start_rrid, last) + 50 if last else 50
    else:
        end_rrid = total_res

    if start_rrid > end_rrid and last > 0:
        # nothing new
        threads[tid] = {"last_scanned_rrid": last, "done_to_since": done}
        return {"prev_needed": not done, "matches": 0, "scanned": 0}

    if last == 0 and total_res:
        # first visit: scan from 1..total, but stop early once before since
        start_rrid = 1
        end_rrid = total_res

    matches = 0
    scanned = 0
    hit_before_since = False
    max_seen_rrid = last

    # If first full scan with known total, walk descending so we can stop at since
    # For delta (last>0), walk ascending for new posts only.
    if last == 0 and total_res:
        rrid_iter = range(total_res, 0, -1)
    else:
        rrid_iter = range(start_rrid, end_rrid + 1)

    for rrid in rrid_iter:
        if last > 0 and rrid <= last:
            continue
        url = show_url(params, tid, rrid)
        try:
            html = fetch_html(session, url, delay)
        except requests.HTTPError as e:
            if e.response is not None and e.response.status_code == 404:
                continue
            print(f"[warn] fetch failed {url}: {e}", file=sys.stderr)
            continue
        except requests.RequestException as e:
            print(f"[warn] fetch failed {url}: {e}", file=sys.stderr)
            continue

        post = parse_show_page(html)
        if not post or post.get("rrid") is None:
            # empty / missing post
            continue

        scanned += 1
        actual_rrid = int(post["rrid"])
        max_seen_rrid = max(max_seen_rrid, actual_rrid)
        published = post.get("published")

        if published is not None and published < since:
            hit_before_since = True
            # On descending first scan, older posts follow — can stop.
            if last == 0 and total_res:
                done = True
                break
            continue

        text = post.get("text") or ""
        if keyword_match(text, keyword):
            if append_match(
                output,
                seen,
                tid,
                actual_rrid,
                published,
                title,
                text,
                keyword,
            ):
                matches += 1
                print(f"[hit] tid={tid} rrid={actual_rrid} date={published}")

    if last == 0 and total_res and not hit_before_since:
        # scanned entire thread still within since window
        done = True
    if last == 0 and total_res is None and hit_before_since:
        done = True

    threads[tid] = {
        "last_scanned_rrid": max(max_seen_rrid, last, end_rrid if total_res else max_seen_rrid),
        "done_to_since": done,
    }
    return {"prev_needed": not done, "matches": matches, "scanned": scanned}


def walk(
    session: requests.Session,
    start_url: str,
    keyword: str,
    since: date,
    delay: float,
    state: dict[str, Any],
    output: Path,
    seen: set[str],
    max_threads: int | None,
) -> None:
    params = extract_path_params(start_url)
    url = start_url
    visited: set[str] = set()
    thread_count = 0

    while url:
        m = TID_RE.search(url)
        if not m:
            print(f"[error] no tid in {url}", file=sys.stderr)
            break
        tid = m.group(1)
        if tid in visited:
            break
        visited.add(tid)
        thread_count += 1
        if max_threads is not None and thread_count > max_threads:
            print(f"[info] max-threads={max_threads} reached, stop")
            break

        st = state["threads"].get(tid, {})
        # Skip fetching list if already done and only need delta on known threads
        # Always need list once for title/total/prev when not done, or first time.
        list_page_url = list_url_for_tid(params, tid) if "thr_res_show" in url else url
        # Prefer the provided url for the first hop
        fetch_url = url if thread_count == 1 else list_page_url

        print(f"[thread] tid={tid} url={fetch_url}")
        try:
            html = fetch_html(session, fetch_url, delay)
        except requests.RequestException as e:
            print(f"[error] list fetch failed: {e}", file=sys.stderr)
            break

        meta = parse_list_page(html, fetch_url)
        title = meta["title"] or f"tid={tid}"
        total_res = meta["total_res"]
        prev_url = meta["prev_url"]
        print(f"  title={title!r} total_res={total_res} prev={prev_url}")

        # If thread already done_to_since and known, only scan new rrids
        result = scan_thread(
            session,
            params,
            tid,
            title,
            total_res,
            keyword,
            since,
            delay,
            state,
            output,
            seen,
        )
        print(
            f"  scanned={result['scanned']} matches={result['matches']} "
            f"prev_needed={result['prev_needed']}"
        )

        # Walk 前スレ only if older threads not yet marked done
        if not result["prev_needed"]:
            # Still walk prev if that prev tid is unknown / not done
            if prev_url:
                prev_tid_m = TID_RE.search(prev_url)
                if prev_tid_m:
                    ptid = prev_tid_m.group(1)
                    pst = state["threads"].get(ptid, {})
                    if pst.get("done_to_since"):
                        print("[info] older threads already done_to_since, stop walk")
                        break
                    # need to continue into prev
                    url = prev_url
                    continue
            break

        if not prev_url:
            # mark done if no older thread
            state["threads"].setdefault(tid, {})
            state["threads"][tid]["done_to_since"] = True
            break
        url = prev_url


def main() -> int:
    args = parse_args()
    since = parse_date(args.since)
    if since is None:
        print(f"[error] invalid --since: {args.since}", file=sys.stderr)
        return 2

    output = Path(args.output)
    state_path = Path(args.state)
    state = load_state(state_path)
    seen = load_seen(output)
    session = make_session()

    try:
        walk(
            session,
            args.url,
            args.keyword,
            since,
            args.delay,
            state,
            output,
            seen,
            args.max_threads,
        )
    finally:
        save_state(state_path, state)

    print(f"[done] output={output} state={state_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
