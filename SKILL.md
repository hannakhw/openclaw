---
agent_roles:
  - curator (자동화)
  - researcher (Claude Code)
  - writer (Claude Code)
  - publisher (자동화)
primary_language: Korean
output_directory: ./articles
tech_stack:
  - WordPress_REST_API
  - Telegram_Bot_API
  - RSS_Feeds
  - Claude_Code_WebSearch
  - SQLite
  - ChromaDB  
---

# 테크 뉴스 하이브리드 에이전트 시스템

## 1. 시스템 개요 및 파이프라인
뉴스 큐레이션/배포는 Python 코드로 자동화하고, 취재/기사 작성은 Claude Code가 직접 수행하는 하이브리드 시스템입니다.

**Lifecycle Flow:**
`collected` → `approved` → `researched` → `written` → `published` → `databased` → `X post` → `completed`

**파이프라인 흐름:**
1. **[큐레이션]** 매일 아침 6시마다 RSS 수집 → 중복 필터 → LLM 평가(점수제) → 상위 10개 기사를 선정하여 텔레그램 알림
2. **[승인]** 텔레그램 봇(`/run`, `1,2,3` 등)으로 기사 승인 → `approved_queue.json` 저장, 상위 5개 기사를 자동 승인 처리
3. **[취재/기사작성]** Claude Code가 DB/Queue 확인 후 WebSearch 및 Markdown/JSON 작성
4. **[배포/완료]** CLI `--publish` 명령으로 WordPress에 업로드 후 `--complete`로 DB 라이프사이클 종료

## 2. 에이전트 상세 스펙

### 2.1 뉴스 큐레이션 에이전트 (Python)
- **수집 소스:** RSS 피드 20개 이상. 중복 URL은 SQLite로 필터링(이미 처리한 URL 제외)
- **평가 기준 (총 10점):** 한국 독자 관련성(3점), 산업 영향도(3점), 시의성(2점), 독자 관심도(2점).
- **실행 명령:** `python3 -m news_curator curate`, `python3 -m news_curator bot`.
- **사용 도구**: `RSS feeds`, `OpenAI API`, `Telegram Bot API`, `SQLite`
- **출력물**: 
`approved_queue.json` - 승인된 기사 대기열, 
`news_curator/news_cache.db` - 통합 기사 DB (라이프사이클 전체 추적)

### 2.2 배포 에이전트 (WordPress API)
`--publish` 명령어 실행 시 Python 스크립트가 로컬 MD 파일을 파싱하여 WordPress에 업로드합니다.
- **Endpoint:** `{{HOMEPAGE_API_URL}}/custom-api/v1/create-post`
- **Auth:** `X-API-Key: {{HOMEPAGE_API_KEY}}` (.env)
- **Method**: `POST` (JSON)
- **작업**: 업로드 성공 시 DB에 자동으로 `published` 상태가 반영됨.
- **출력물**: 배포 완료 리포트, 배포된 URL 목록


**Payload Fields & Category Mapping:**
| 필드명 | 타입 | 설명 (비고) |
|---|---|---|
| `external_id` | String | 에이전트 시스템 내 기사 고유 ID |
| `title` | String | 기사 제목 (15~25자 권장) |
| `body` | String | 기사 본문 (마크다운 → HTML 변환) |
| `category_id` | Integer | 하단 매핑 테이블 참조 변환 |
| `tags` / `related_keywords` | Array | 태그 및 키워드 리스트 |
| `status` | String | 무조건 `"draft"`로 고정 |
| `excerpt` | String | 기사 요약문 |

**CATEGORY_MAP 매핑:**
하드웨어(85), 소프트웨어(86), 인공지능(87), 모빌리티(88), 엔터테인먼트(89), 바이오헬스(90), 에너지(91), 스타트업(92), R&D(93), 정책(94)

**[페이로드 작성 로직]**
1. `category` 필드는 반드시 `CATEGORY_MAP`을 참조하여 정수형 ID로 변환할 것.
2. 기사 본문(`body`)은 마크다운을 HTML로 변환하여 전송할 것.
3. `status`는 항상 `"draft"`로 설정하여 즉시 발행되지 않도록 할 것.
4. 전송 성공 시 서버로부터 받은 응답 상태 코드가 201(또는 200)인지 확인할 것.

## 3. 통합 데이터베이스 및 검색 (SQLite & ChromaDB)

### 3.1 SQLite Schema (`news_curator/news_cache.db`)
모든 기사의 라이프사이클과 메타데이터를 추적합니다.
**DB 스키마 (processed_news 테이블)**:
| 컬럼 | 타입 | 설명 |
|------|------|------|
| id | TEXT PK | 기사 고유 ID |
| url | TEXT UNIQUE | 원본 URL |
| title | TEXT | 기사 제목 |
| source | TEXT | 출처 매체명 |
| status | TEXT | collected→approved→researched→written→published→completed |
| collected_at | TEXT | 수집 시각 |
| importance_score | INTEGER | 큐레이션 중요도 점수 |
| approved_at | TEXT | 승인 시각 |
| approval_score | INTEGER | 승인 점수 |
| approval_reason | TEXT | 승인 사유 |
| approval_keywords | TEXT | 승인 키워드 (JSON array) |
| evaluated_category | TEXT | 평가된 카테고리 |
| research_log_path | TEXT | 리서치 로그 파일 경로 |
| md_path | TEXT | 기사 MD 파일 경로 |
| json_path | TEXT | 기사 JSON 메타데이터 경로 |
| wp_status | TEXT | WordPress 발행 상태 (draft) |
| completed_at | TEXT | 최종 완료 시각 |

**article_sources 테이블** (기사별 출처 목록):
| 컬럼 | 타입 | 설명 |
|------|------|------|
| article_id | TEXT FK | 기사 ID |
| source_url | TEXT | 출처 URL |
| source_title | TEXT | 출처 제목 |
| source_type | TEXT | original / additional |


### 3.2 Vector Search (ChromaDB)
- **저장소:** `news_curator/chroma_db/` (`.gitignore` 포함, 재생성 가능).
- **모델:** `paraphrase-multilingual-MiniLM-L12-v2` (384-dim, 한국어 지원).
- **동작 방식:** `db.update_article_written()` 호출 시 자동 인덱싱되며, CLI(`--search "키워드"`, `--similar <id>`)를 통해 코사인 유사도 기반 검색을 지원합니다. 수동 인덱싱은 `--index`.

## 4. 작업 인계 로그 시스템 (Handoff Log)
에이전트 간 작업이 넘어갈 때 기록되는 시스템 로그 규격입니다.
```
[HANDOFF LOG]
- 타임스탬프: YYYY-MM-DD HH:MM:SS
- 발신 에이전트: (에이전트명)
- 수신 에이전트: (에이전트명)
- 작업 상태: (성공/실패/부분완료)
- 전달 데이터: (파일 경로 또는 데이터 요약)
- 비고: (특이사항)
```