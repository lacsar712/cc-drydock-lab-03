#!/usr/bin/env bash
# drydock-03 · 真实 uvicorn 端口五页依次核 03 切口（curl + cookie 会话）
# 用法：bash tests/verify_dd_f03_http.sh
set -u
cd "$(dirname "$0")/.." || exit 2

PY=/tmp/ddvenv/bin/python
PORT=12920
BASE="http://127.0.0.1:${PORT}"
DATA_DIR="$(mktemp -d /tmp/dd-f03-http-XXXXXX)"
JAR="$(mktemp /tmp/dd-f03-cookies-XXXXXX)"
OUT="_dd_f03_http_5pages.log"
UVLOG="_dd_f03_uvicorn.log"

echo "DRYDOCK_DATA=${DATA_DIR}" | tee "$OUT"
DRYDOCK_DATA="${DATA_DIR}" "${PY}" -m uvicorn main:app \
  --host 127.0.0.1 --port "${PORT}" --app-dir backend \
  > "${UVLOG}" 2>&1 &
UV_PID=$!
echo "uvicorn_pid=${UV_PID}" | tee -a "$OUT"

cleanup() { kill "${UV_PID}" 2>/dev/null; rm -f "$JAR"; }
trap cleanup EXIT

# 等就绪（最多 30s）
ready=0
for i in $(seq 1 60); do
  code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 2 "${BASE}/login" || true)"
  if [ "$code" = "200" ]; then ready=1; break; fi
  sleep 0.5
done
echo "server_ready=${ready}" | tee -a "$OUT"
[ "$ready" = "1" ] || { echo "SERVER_NOT_READY"; tail -30 "${UVLOG}" | tee -a "$OUT"; exit 1; }

# 登录 dispatcher
login_code="$(curl -s -o /dev/null -w '%{http_code}' -c "$JAR" \
  -X POST "${BASE}/login" -d 'username=dispatcher&password=drydock')"
echo "login_POST_status=${login_code} (期望 303)" | tee -a "$OUT"

# 五页依次核验
declare -a PAGES=(
  "1_进坞申请|/dock-intake|未排坞详情（禁测厚闸）|unberthed-table"
  "2_船体测厚|/hull-thickness|未排坞禁测厚详情|unmeasurable-table"
  "3_船名册|/ships|未排坞禁测厚明细|unberthed-table"
  "4_修复工单|/repair-orders||"
  "5_适航放行证|/seaworth-cert||"
)
pass=0; total=0
for spec in "${PAGES[@]}"; do
  IFS='|' read -r label path marker panel <<< "$spec"
  total=$((total+1))
  body="$(curl -s -b "$JAR" -w '\n__HTTP__%{http_code}' "${BASE}${path}")"
  code="${body##*__HTTP__}"; html="${body##*$'\n'__HTTP__}"; html="${body%$'\n'__HTTP__*}"
  ok_page=0
  [ "$code" = "200" ] && ok_page=1
  marker_hit="-"; panel_hit="-"
  if [ -n "$marker" ]; then
    if printf '%s' "$html" | grep -qF "$marker"; then marker_hit="HIT"; else marker_hit="MISS"; fi
    if [ -n "$panel" ] && printf '%s' "$html" | grep -qF "id=\"${panel}\""; then panel_hit="HIT"; else panel_hit="MISS"; fi
  fi
  echo "[${label}] GET ${path} status=${code} bytes=${#html} 文案[${marker:-无}]={$marker_hit} 面板[${panel:-无}]={$panel_hit}" | tee -a "$OUT"
  if [ "$code" = "200" ] && { [ -z "$marker" ] || [ "$marker_hit" = "HIT" ]; } && { [ -z "$panel" ] || [ "$panel_hit" = "HIT" ]; }; then
    pass=$((pass+1))
  fi
done

# 影子对账 + 写口闸（真实 HTTP）
echo "----- GET /api/occupancy/reconcile -----" | tee -a "$OUT"
curl -s -b "$JAR" "${BASE}/api/occupancy/reconcile" | "${PY}" -m json.tool --no-ensure-ascii 2>/dev/null | tee -a "$OUT" || true

echo "----- POST /api/thickness ship3（未排坞，期望 400）-----" | tee -a "$OUT"
curl -s -b "$JAR" -w '\nHTTP_STATUS=%{http_code}\n' -X POST "${BASE}/api/thickness" \
  -H 'Content-Type: application/json' \
  -d '{"ship_id":3,"zone_code":"D-HTTP-03","plate_side":"底板","reading_mm":8.1,"min_allow_mm":9.0,"berth_key":"7号坞位"}' | tee -a "$OUT"

echo "----- POST /api/thickness ship1（海岚号已排坞2号坞位，期望 201）-----" | tee -a "$OUT"
curl -s -b "$JAR" -w '\nHTTP_STATUS=%{http_code}\n' -X POST "${BASE}/api/thickness" \
  -H 'Content-Type: application/json' \
  -d '{"ship_id":1,"zone_code":"D-HTTP-OK","plate_side":"底板","reading_mm":10.6,"min_allow_mm":9.0,"berth_key":"2号坞位"}' | tee -a "$OUT"

echo "----- observer 只读写（期望 403）-----" | tee -a "$OUT"
JAR2="$(mktemp /tmp/dd-f03-cookies-obs-XXXXXX)"
curl -s -o /dev/null -c "$JAR2" -X POST "${BASE}/login" -d 'username=observer&password=drydock'
curl -s -b "$JAR2" -w '\nHTTP_STATUS=%{http_code}\n' -X POST "${BASE}/api/thickness" \
  -H 'Content-Type: application/json' \
  -d '{"ship_id":3,"zone_code":"X","plate_side":"底板","reading_mm":1,"min_allow_mm":2}' | tee -a "$OUT"
rm -f "$JAR2"

echo "HTTP_FIVE_PAGES_PASS=${pass}/${total}" | tee -a "$OUT"
[ "$pass" = "$total" ]
