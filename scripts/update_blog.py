#!/usr/bin/env python3
"""기리 랩 네이버 블로그 RSS를 읽어 posts.json을 갱신합니다.

사용법:
    python3 scripts/update_blog.py            # posts.json 갱신
    python3 scripts/update_blog.py --dry-run  # 파일을 쓰지 않고 결과만 출력

RSS: https://rss.blog.naver.com/giri_hun.xml
결과: 저장소 루트의 posts.json (최신 글 6개)
  - title       : RSS 제목
  - car         : 제목 앞머리 [차량명] 에서 뽑은 차종
  - link        : 추적 파라미터를 뗀 블로그 글 주소
  - pubDate     : YYYY.MM.DD
  - description : HTML 태그·해시태그 기호를 걷어낸 90자 이내 요약
"""

from __future__ import annotations

import json
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html import unescape
from pathlib import Path

RSS_URL = "https://rss.blog.naver.com/giri_hun.xml"
POST_COUNT = 6
SUMMARY_LIMIT = 90
ROOT = Path(__file__).resolve().parent.parent
OUT_PATH = ROOT / "posts.json"
KST = timezone(timedelta(hours=9))
USER_AGENT = "Mozilla/5.0 (compatible; girilab-homepage-sync/1.0)"


def fetch_rss(url: str = RSS_URL, retries: int = 3) -> bytes:
    last_error: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            req = urllib.request.Request(
                url, headers={"User-Agent": USER_AGENT, "Accept": "application/rss+xml, application/xml;q=0.9, */*;q=0.8"}
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                return resp.read()
        except Exception as exc:  # noqa: BLE001 - 재시도 후 그대로 보고
            last_error = exc
            print(f"[warn] RSS 요청 실패 ({attempt}/{retries}): {exc}", file=sys.stderr)
    raise SystemExit(f"[error] RSS를 가져오지 못했습니다: {last_error}")


def clean_text(raw: str) -> str:
    """HTML 태그를 걷어내고 공백을 정리합니다."""
    text = unescape(raw or "")
    text = re.sub(r"<\s*(script|style)[^>]*>.*?<\s*/\s*\1\s*>", " ", text, flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = text.replace("#", " ")
    text = re.sub(r"\s+", " ", text).strip()
    return text


def summarize(raw: str, limit: int = SUMMARY_LIMIT) -> str:
    text = clean_text(raw)
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


def format_pubdate(raw: str) -> str:
    raw = (raw or "").strip()
    if not raw:
        return ""
    try:
        return parsedate_to_datetime(raw).astimezone(KST).strftime("%Y.%m.%d")
    except Exception:  # noqa: BLE001 - 형식이 다르면 직접 읽어 본다
        for fmt in ("%Y-%m-%d", "%Y.%m.%d"):
            try:
                return datetime.strptime(raw[:10], fmt).strftime("%Y.%m.%d")
            except ValueError:
                continue
    return ""


def strip_tracking(link: str) -> str:
    return (link or "").split("?")[0].strip()


def extract_car(title: str) -> str:
    match = re.match(r"^\s*\[([^\]]+)\]", title)
    return match.group(1).strip() if match else ""


def parse_posts(xml_bytes: bytes, count: int = POST_COUNT) -> list[dict]:
    root = ET.fromstring(xml_bytes)
    channel = root.find("channel")
    if channel is None:
        raise SystemExit("[error] RSS에 channel이 없습니다.")

    posts: list[dict] = []
    for item in channel.findall("item"):
        title = clean_text(item.findtext("title") or "")
        link = strip_tracking(item.findtext("link") or "")
        if not title or not link:
            continue
        posts.append(
            {
                "title": title,
                "car": extract_car(title),
                "link": link,
                "pubDate": format_pubdate(item.findtext("pubDate") or ""),
                "description": summarize(item.findtext("description") or ""),
            }
        )
        if len(posts) >= count:
            break

    if not posts:
        raise SystemExit("[error] RSS에서 글을 찾지 못했습니다.")
    return posts


def build_document(posts: list[dict]) -> dict:
    return {"source": RSS_URL, "posts": posts}


def main(argv: list[str]) -> int:
    dry_run = "--dry-run" in argv
    xml_bytes = fetch_rss()
    posts = parse_posts(xml_bytes)
    document = build_document(posts)
    payload = json.dumps(document, ensure_ascii=False, indent=2) + "\n"

    if dry_run:
        print(payload)
        return 0

    previous = OUT_PATH.read_text(encoding="utf-8") if OUT_PATH.exists() else ""
    OUT_PATH.write_text(payload, encoding="utf-8")
    if previous == payload:
        print(f"[ok] 변경 없음 — posts.json ({len(posts)}개) 그대로")
    else:
        print(f"[ok] posts.json 갱신 — 최신 {len(posts)}개")
        for post in posts:
            print(f"  - {post['pubDate']} {post['car']} · {post['title'][:40]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
