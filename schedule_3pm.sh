#!/bin/bash
# 오후 3시 자동 파이프라인 예약 실행 스크립트
# 실행: bash schedule_3pm.sh

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
LOG_FILE="$SCRIPT_DIR/auto_pipeline_$(date +%Y%m%d_%H%M).log"

# 3시까지 대기 시간 계산
TARGET_HOUR=15
TARGET_MIN=0
CURRENT_EPOCH=$(date +%s)
TARGET_EPOCH=$(date -j -f "%Y-%m-%d %H:%M:%S" "$(date +%Y-%m-%d) ${TARGET_HOUR}:$(printf '%02d' $TARGET_MIN):00" +%s 2>/dev/null)

if [ -z "$TARGET_EPOCH" ]; then
    # fallback
    TARGET_EPOCH=$(python3 -c "from datetime import datetime; t=datetime.now().replace(hour=$TARGET_HOUR,minute=$TARGET_MIN,second=0); print(int(t.timestamp()))")
fi

WAIT_SECONDS=$((TARGET_EPOCH - CURRENT_EPOCH))

if [ "$WAIT_SECONDS" -le 0 ]; then
    echo "⚠️  이미 오후 3시가 지났습니다. 즉시 실행합니다."
    WAIT_SECONDS=0
else
    HOURS=$((WAIT_SECONDS / 3600))
    MINS=$(( (WAIT_SECONDS % 3600) / 60))
    echo "⏰ 오후 3시까지 ${HOURS}시간 ${MINS}분 대기"
    echo "   로그: $LOG_FILE"
    echo "   취소: kill $$"
fi

sleep $WAIT_SECONDS

echo "🚀 파이프라인 시작: $(date '+%Y-%m-%d %H:%M:%S')"
cd "$SCRIPT_DIR"
python3 -m news_curator.auto_pipeline --top 5 2>&1 | tee "$LOG_FILE"
echo "✅ 파이프라인 종료: $(date '+%Y-%m-%d %H:%M:%S')"
