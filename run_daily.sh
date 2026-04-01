#!/bin/bash
# 일일 뉴스 파이프라인 셸 래퍼 (3단계 분리 실행)
# Phase 1: Python — RSS 수집 + 자동 승인
# Phase 2: Claude Code — 심층 취재 + 기사 작성
# Phase 3: Python — 일괄 배포 (WordPress + X + 텔레그램 요약)

set -euo pipefail

PROJECT_DIR="/Users/alookso/Desktop/news agent"
CLAUDE="/Users/alookso/.local/bin/claude"
LOGS_DIR="${PROJECT_DIR}/logs"
TODAY=$(date +%Y-%m-%d)
LOG_FILE="${LOGS_DIR}/daily_${TODAY}.log"

cd "${PROJECT_DIR}"

# .env 환경변수 로드
if [ -f .env ]; then
    set -a
    source .env
    set +a
fi

mkdir -p "${LOGS_DIR}"

log() {
    echo "[$(date '+%H:%M:%S')] $1" | tee -a "${LOG_FILE}"
}

log "===== 일일 파이프라인 시작 ====="

# Phase 1: RSS 수집 + 자동 승인
log "[Phase 1] RSS 수집 + 자동 승인"
python3 -m news_curator.daily_pipeline --collect 2>&1 | tee -a "${LOG_FILE}"

# Phase 2: Claude Code 심층 취재 + 기사 작성 (헤드리스)
log "[Phase 2] Claude Code 심층 취재 시작"
$CLAUDE -p "먼저 CLAUDE.md와 SKILL.md를 읽고 기사 작성 가이드라인과 시스템 스펙을 숙지해. 그 다음 approved_queue.json의 pending 기사들을 순서대로 취재하고 기사를 작성해. 각 기사마다: 1) WebFetch로 원문 수집 2) WebSearch로 3개+ 교차 검증 소스 수집 3) research_log에 리서치 로그 저장 4) articles/에 MD+JSON 작성 (CLAUDE.md 4절 포맷 준수) 5) DB 업데이트 (db.update_article_written + db.save_article_sources). 모든 기사 완료 후 종료." \
    --permission-mode bypassPermissions \
    --model sonnet \
    2>&1 | tee -a "${LOG_FILE}"

# Phase 3: 일괄 배포
log "[Phase 3] 일괄 배포 시작"
python3 -m news_curator.daily_pipeline --publish-all 2>&1 | tee -a "${LOG_FILE}"

log "===== 일일 파이프라인 완료 ====="

# 30일 초과 로그 삭제
find "${LOGS_DIR}" -name "daily_*.log" -mtime +30 -delete 2>/dev/null || true
