# 기리 랩 (GIRI Lab) 홈페이지

부산 금정구 남산동의 1인 자동차 디테일링 샵 **기리 랩**의 공식 홈페이지입니다.
GitHub Pages로 https://girilab01.github.io/ 에서 서비스됩니다.

## 구성

| 파일 | 설명 |
| --- | --- |
| `index.html` | 홈페이지 본문 (한 페이지 구성: 소개 · 주요 시공 · 작업 기록 · 오시는 길) |
| `posts.json` | 네이버 블로그 최신 글 6개 (제목 · 주소 · 날짜 · 요약). `scripts/update_blog.py`가 생성 |
| `scripts/update_blog.py` | 네이버 블로그 RSS(`https://rss.blog.naver.com/giri_hun.xml`)를 읽어 `posts.json` 갱신 |
| `logo.jpg`, `camry-*.jpg` | 로고와 토요타 캠리 작업 사진 |

매일 새 글 반영은 Pickle 예약 작업(`🔄 기리 랩 블로그 자동 동기화`, 매일 03:10)이
`scripts/update_blog.py`를 돌려 `posts.json`이 바뀌었을 때만 커밋·푸시합니다.
(저장소 안 GitHub Actions 워크플로우는 Pickle의 GitHub 앱에 `workflows` 권한이 없어 올릴 수 없었습니다.
나중에 그 권한을 켜면 `.github/workflows/sync-blog.yml`을 그대로 넣어 Actions로 옮길 수 있습니다.)

## 블로그 동기화

```bash
python3 scripts/update_blog.py            # posts.json 갱신
python3 scripts/update_blog.py --dry-run  # 결과만 확인
```

`posts.json`의 `posts` 배열을 `index.html`이 그대로 읽어 "블로그 작업 기록" 카드로 보여 줍니다.
불러오지 못하면 페이지에 기본 글 4개가 대신 표시됩니다.

## 수정 방법

- 문구·주소·영업시간 등은 `index.html`에서 바로 고치면 됩니다 (푸시 후 1~2분 내 반영).
- 사진을 바꾸려면 같은 파일 이름으로 덮어쓰면 됩니다.
- 블로그 글은 따로 손대지 않아도 매일 자동으로 갱신됩니다.
