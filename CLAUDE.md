# 테크 뉴스 하이브리드 에이전트 시스템

이 프로젝트는 뉴스 큐레이션(Python 자동화) + 취재/기사 작성(Claude Code) + 배포(Python 자동화)로 구성된 하이브리드 시스템이다. 상세 가이드는 `SKILL.md` 참조.

## 환경 규칙

- **반드시 `python3`을 사용할 것** (`python` 명령은 이 환경에서 없음)
- `.env` 파일에서 API 키를 읽어올 것 (HOMEPAGE_API_URL, HOMEPAGE_API_KEY, TELEGRAM_BOT_TOKEN 등)
- 작업 디렉토리: `/Users/alookso/Desktop/news agent`

## 파이프라인 명령어

```bash
# 1. 뉴스 수집 + 텔레그램 알림
python3 -m news_curator curate

# 2. 텔레그램 봇 실행 (승인 버튼 처리)
python3 -m news_curator bot

# 3. 승인 대기열 확인
python3 -m news_curator.run_pipeline --show

# 4. WordPress 업로드
python3 -m news_curator.run_pipeline --publish "articles/YYYY-MM-DD-제목.md"

# 5. 큐에서 완료 처리
python3 -m news_curator.run_pipeline --complete <article_id>

# 6. 기사 DB 목록 조회
python3 -m news_curator.run_pipeline --db
python3 -m news_curator.run_pipeline --db --status written --limit 20

# 7. 기사 DB 상세 조회 (ID 앞 몇 글자만 입력해도 됨)
python3 -m news_curator.run_pipeline --db --id <article_id>

# 8. 기존 데이터 DB 마이그레이션 (최초 1회, 반복 실행 안전)
python3 -m news_curator.run_pipeline --migrate

# 9. 의미 기반 기사 검색 (ChromaDB 벡터 검색)
python3 -m news_curator.run_pipeline --search "AI 에너지 전력 소비"

# 10. 특정 기사와 유사한 기사 찾기
python3 -m news_curator.run_pipeline --similar <article_id>

# 11. 전체 기사 벡터 인덱싱 (최초 1회 또는 재구축)
python3 -m news_curator.run_pipeline --index
```

## 통합 기사 DB

기사 라이프사이클을 하나의 SQLite DB(`news_curator/news_cache.db`)에서 추적한다.

**상태 흐름**: `collected` → `approved` → `researched` → `written` → `published` → `completed`

**DB 동기화 시점** (자동):
- 텔레그램 승인 시 → `approved` + 승인 점수/사유/키워드 기록
- `--publish` 실행 시 → `written` + `published` + 파일 경로 기록
- `--complete` 실행 시 → `completed` + 완료 시각 기록

**수동 DB 함수** (취재/기사 작성 시 Claude Code가 호출):
```python
from news_curator import db

# 취재 완료 후 리서치 로그 경로 기록
db.update_article_research(article_id, "research_log/xxx_research.json")

# 기사 작성 완료 후 파일 경로 기록
db.update_article_written(article_id, "articles/xxx.md", "articles/xxx.json")

# 출처 목록 저장
db.save_article_sources(article_id, [
    {"url": "https://...", "title": "The Verge", "type": "original"},
    {"url": "https://...", "title": "Reuters", "type": "additional"},
])

# Claude Code가 직접 만든 기사의 DB 레코드 보장
db.ensure_article_exists(article_id, {"url": "...", "title": "...", "category": "..."})
```

## 벡터 검색 (ChromaDB)

ChromaDB + sentence-transformers로 의미 기반 기사 검색을 지원한다.

- **저장 위치**: `news_curator/chroma_db/` (`.gitignore`에 포함, 로컬 재생성 가능)
- **임베딩 모델**: `paraphrase-multilingual-MiniLM-L12-v2` (384차원, 한국어 지원)
- **자동 인덱싱**: `db.update_article_written()` 호출 시 ChromaDB에도 자동 인덱싱
- **수동 인덱싱**: `--index` 명령으로 전체 기사 일괄 인덱싱
- **의미 검색**: `--search "키워드"` → 코사인 유사도 기반 결과 반환
- **유사 기사**: `--similar <article_id>` → 해당 기사와 유사한 기사 목록

## 취재 규칙

1. **병렬 취재**: 승인된 기사가 여러 개면 Task 도구로 리서치 에이전트를 병렬 실행
2. **소스 최소 3개 이상**: WebFetch(원문) + WebSearch(추가 소스) 교차 검증
3. **리서치 로그 저장**: 취재 결과를 `research_log/` 폴더에 JSON으로 저장
   - 파일명: `research_log/{주제}_research.json`
   - 포함 항목: 수치 데이터, 인용구, 출처 URL, 한국 시사점
   - 저장 후 `db.update_article_research(article_id, log_path)` 호출
4. **중복 주제 통합**: 같은 주제의 기사가 여러 개 승인되면 하나로 통합 작성

## 기사 작성 필수 규칙

### 파일 출력 (반드시 2개 파일)

**1. 기사 본문**: `articles/YYYY-MM-DD-제목.md`
**2. 메타데이터**: `articles/YYYY-MM-DD-제목.json`

### 문체 규칙

- **문장 끝은 반드시 '-이다, -하다' 기사체**
- 능동태 위주, 짧은 문장
- 영어 → 한글 변환 (OpenAI → 오픈AI, EU → 유럽연합)
- 낯선 고유명사: 한글 먼저 + 괄호 영문 병기 (예: 파이슨(Phison))
- 달러 금액: 원화 환산 병기 (환율 1,450원 기준, 예: 40억 달러(약 5조 8,000억 원))
- 수치 데이터 최소 5개 이상
- 관계자 인용구 최대한 포함

### 필수 체크리스트 (기사 작성 후 확인)

- [ ] 리드문(> 인용문)이 본문 첫 줄에 있는가?
- [ ] 핵심 요약 표(마크다운 테이블)가 기사 중간에 있는가?
- [ ] 수치 데이터가 5개 이상 포함되었는가?
- [ ] 문장 끝이 '-이다/-하다' 기사체인가?
- [ ] 한국 독자 시사점 단락이 포함되었는가?
- [ ] 리서치 로그가 `research_log/`에 저장되었는가?
- [ ] DB에 리서치 로그 경로가 기록되었는가? (`db.update_article_research()`)
- [ ] DB에 출처 목록이 저장되었는가? (`db.save_article_sources()`)

## WordPress 업로드 규칙

- 반드시 `--publish` CLI를 사용
- 업로드 후 반드시 `--complete <article_id>`로 큐에서 완료 처리
- status는 항상 "draft"
- 업로드 실패 시 수동으로 curl 업로드하지 말고 CLI 재시도

## 주의사항

- WebFetch가 클라이언트 렌더링 페이지(Google Blog 등)에서 실패하면 WebSearch로 대체
- 동일 주제 중복 기사는 하나로 통합 (별도 기사 작성하지 않음)
- 큐 비우기 요청 시 `approved_queue.json`의 pending/processing/completed 모두 빈 배열로 초기화
- DB 마이그레이션(`--migrate`)은 여러 번 돌려도 안전 (멱등성 보장)
- `--db` 명령으로 기사 현황을 수시로 확인 가능
