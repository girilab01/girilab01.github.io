#!/usr/bin/env python3
"""기리 랩 네이버 블로그 RSS를 읽어 posts.json과 글 썸네일을 갱신합니다.

사용법:
    python3 scripts/update_blog.py            # posts.json 갱신 + 썸네일 내려받기
    python3 scripts/update_blog.py --dry-run  # 파일을 쓰지 않고 결과만 출력
    python3 scripts/update_blog.py --refresh-images  # 이미 있는 썸네일도 다시 받기

RSS: https://rss.blog.naver.com/giri_hun.xml
결과: 저장소 루트의 posts.json (최신 글 6개), images/posts/{logNo}.jpg
  - title       : RSS 제목
  - car         : 제목 앞머리 [차량명] 에서 뽑은 차종
  - link        : 추적 파라미터를 뗀 블로그 글 주소
  - pubDate     : YYYY.MM.DD
  - description : HTML 태그·해시태그 기호를 걷어낸 90자 이내 요약
  - image       : 글 대표 이미지 경로(images/posts/{logNo}.jpg), 실패 시 ""
"""

from __future__ import annotations

import io
import json
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html import unescape
from pathlib import Path

from PIL import Image

RSS_URL = "https://rss.blog.naver.com/giri_hun.xml"
POST_COUNT = 6
SUMMARY_LIMIT = 90
IMAGE_MAX_SIDE = 1600
IMAGE_QUALITY = 82
HIGH_RES_TYPE = "w2000"
MOBILE_POST_URL = "https://m.blog.naver.com/giri_hun/{log_no}"
BLOG_REFERER = "https://m.blog.naver.com/"
ROOT = Path(__file__).resolve().parent.parent
OUT_PATH = ROOT / "posts.json"
IMAGE_DIR = ROOT / "images" / "posts"
KST = timezone(timedelta(hours=9))
USER_AGENT = "Mozilla/5.0 (compatible; girilab-homepage-sync/1.0)"
MOBILE_UA = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"
)
OG_IMAGE_RE = re.compile(
    r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']', re.I
)


def fetch(url: str, retries: int = 3, mobile: bool = False, referer: str | None = None) -> bytes:
    last_error: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            headers = {
                "User-Agent": MOBILE_UA if mobile else USER_AGENT,
                "Accept": "text/html,application/xhtml+xml,image/jpeg,image/*,*/*;q=0.8",
                "Accept-Language": "ko-KR,ko;q=0.9",
            }
            if referer:
                headers["Referer"] = referer
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=30) as resp:
                return resp.read()
        except Exception as exc:  # noqa: BLE001 - 재시도 후 그대로 보고
            last_error = exc
            print(f"[warn] 요청 실패 ({attempt}/{retries}) {url}: {exc}", file=sys.stderr)
    raise RuntimeError(f"가져오지 못했습니다: {url} ({last_error})")


def fetch_rss(url: str = RSS_URL, retries: int = 3) -> bytes:
    try:
        return fetch(url, retries=retries)
    except RuntimeError as exc:
        raise SystemExit(f"[error] RSS를 가져오지 못했습니다: {exc}") from exc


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


def extract_log_no(link: str) -> str:
    match = re.search(r"/(\d{6,})/?$", link or "")
    return match.group(1) if match else ""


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
        log_no = extract_log_no(link)
        posts.append(
            {
                "title": title,
                "car": extract_car(title),
                "link": link,
                "logNo": log_no,
                "pubDate": format_pubdate(item.findtext("pubDate") or ""),
                "description": summarize(item.findtext("description") or ""),
                "image": f"images/posts/{log_no}.jpg" if log_no else "",
            }
        )
        if len(posts) >= count:
            break

    if not posts:
        raise SystemExit("[error] RSS에서 글을 찾지 못했습니다.")
    return posts


def find_og_image(log_no: str) -> str:
    """글 모바일 페이지의 og:image 주소를 찾습니다."""
    html = fetch(MOBILE_POST_URL.format(log_no=log_no), mobile=True).decode("utf-8", "replace")
    match = OG_IMAGE_RE.search(html)
    if not match:
        raise ValueError("og:image 태그가 없습니다")
    url = unescape(match.group(1)).strip()
    if not url.startswith("http"):
        raise ValueError(f"og:image 주소가 올바르지 않습니다: {url}")
    return url


def highres_candidates(og_url: str) -> list[str]:
    """og:image(썸네일) 주소에서 원본 고해상도 후보 주소들을 만듭니다.

    네이버 og:image는 blogthumb.pstatic.net의 축소 썸네일(?type=w2)이라
    같은 경로의 원본(postfiles.pstatic.net)에 type=w2000을 붙여 고해상도로 받는다.
    """
    base = og_url.split("?")[0]
    base = re.sub(r"^https?://blogthumb\.pstatic\.net/", "https://postfiles.pstatic.net/", base)
    # 마지막에는 og:image 원래 주소로 폴백
    return [f"{base}?type={HIGH_RES_TYPE}", f"{base}?type=w966", og_url]


def save_thumbnail(image_url: str, dest: Path) -> tuple[int, int]:
    """대표 이미지를 내려받아 max 1600px / JPEG q82으로 저장합니다.

    고해상도 후보 주소부터 차례로 시도하고, 모두 실패하면 원래 주소로 받습니다.
    """
    im = None
    last_error: Exception | None = None
    for candidate in highres_candidates(image_url):
        try:
            raw = fetch(candidate, mobile=True, referer=BLOG_REFERER)
            with Image.open(io.BytesIO(raw)) as opened:
                opened.load()
                im = opened.convert("RGB")
            break
        except Exception as exc:  # noqa: BLE001 - 다음 후보 주소로 폴백
            last_error = exc
    if im is None:
        raise RuntimeError(f"대표 이미지를 받지 못했습니다: {last_error}")
    with im:
        if max(im.size) > IMAGE_MAX_SIDE:
            im.thumbnail((IMAGE_MAX_SIDE, IMAGE_MAX_SIDE), Image.LANCZOS)
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(".tmp")
        im.save(tmp, "JPEG", quality=IMAGE_QUALITY, optimize=True, progressive=True)
        size = im.size
    tmp.replace(dest)
    return size


def update_images(posts: list[dict], refresh: bool = False, dry_run: bool = False) -> list[dict]:
    """각 글의 썸네일을 images/posts/{logNo}.jpg로 준비하고 결과를 출력합니다."""
    for post in posts:
        log_no = post.get("logNo") or ""
        if not log_no:
            post["image"] = ""
            print("  · (건너뜀) 글 번호를 찾지 못했습니다")
            continue
        dest = IMAGE_DIR / f"{log_no}.jpg"
        rel = f"images/posts/{log_no}.jpg"
        post["image"] = rel
        if dest.exists() and not refresh:
            print(f"  · 이미 있음 {rel}")
            continue
        if dry_run:
            print(f"  · (예정) {rel} <- og:image")
            continue
        try:
            url = find_og_image(log_no)
            size = save_thumbnail(url, dest)
            print(f"  · 저장 {rel} ({size[0]}x{size[1]}, {dest.stat().st_size // 1024}KB)")
        except Exception as exc:  # noqa: BLE001 - 실패해도 카드는 이미지 없이 뜬다
            post["image"] = ""
            print(f"  · [warn] 썸네일 실패 {log_no}: {exc}", file=sys.stderr)
    return posts


def build_document(posts: list[dict]) -> dict:
    clean = []
    for post in posts:
        item = dict(post)
        item.pop("logNo", None)  # 사이트에서 쓰지 않는 내부 값
        clean.append(item)
    return {"source": RSS_URL, "posts": clean}


def main(argv: list[str]) -> int:
    dry_run = "--dry-run" in argv
    refresh = "--refresh-images" in argv
    xml_bytes = fetch_rss()
    posts = parse_posts(xml_bytes)
    posts = update_images(posts, refresh=refresh, dry_run=dry_run)
    document = build_document(posts)
    payload = json.dumps(document, ensure_ascii=False, indent=2) + "\n"

    if dry_run:
        print(payload)
        return 0

    previous = OUT_PATH.read_text(encoding="utf-8") if OUT_PATH.exists() else ""
    OUT_PATH.write_text(payload, encoding="utf-8")
    with_image = sum(1 for post in posts if post.get("image"))
    if previous == payload:
        print(f"[ok] 변경 없음 — posts.json ({len(posts)}개, 썸네일 {with_image}개) 그대로")
    else:
        print(f"[ok] posts.json 갱신 — 최신 {len(posts)}개, 썸네일 {with_image}개")
        for post in posts:
            print(f"  - {post['pubDate']} {post['car']} · {post['title'][:40]} · {post['image'] or '(이미지 없음)'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
