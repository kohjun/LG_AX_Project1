#!/bin/sh
# n8n을 켜기 전에 이 폴더의 흐름과 데이터베이스 접속 정보를 n8n에 넣는다.
# 켤 때마다 다시 넣는다. 그래서 흐름의 원본은 이 폴더이고, n8n 화면에서 고친 것은 다음에 켤 때 이 폴더의 것으로 돌아간다.
set -e
node /up/bake.js /tmp/up

load() {
  n8n import:credentials --input=/tmp/up/credentials.json
}
alive() {
  node -e "fetch('http://127.0.0.1:5678/healthz').then((r) => process.exit(r.ok ? 0 : 1), () => process.exit(1))"
}
if ! load; then
  # 처음 켠 n8n에는 접속 정보를 잠글 열쇠가 아직 없다. 열쇠는 n8n이 켜질 때 생기므로 한 번 켰다가 끄고 다시 넣는다
  n8n start &
  first=$!
  tries=0
  until alive; do
    tries=$((tries + 1))
    [ "$tries" -lt 120 ] || { echo "n8n이 켜지지 않아 접속 정보를 넣지 못했습니다."; exit 1; }
    sleep 1
  done
  kill "$first"
  wait "$first" || true
  load
fi
n8n import:workflow --input=/tmp/up/workflow.json
# 흐름의 번호는 bake.js가 적어 준다. 흐름이 늘어도 여기는 고치지 않는다
for id in $(cat /tmp/up/ids.txt); do
  n8n publish:workflow --id="$id"
done
rm -rf /tmp/up
exec n8n
