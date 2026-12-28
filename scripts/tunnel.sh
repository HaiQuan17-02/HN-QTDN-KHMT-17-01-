#!/usr/bin/env bash
# Quản lý đường hầm HTTPS công khai (Cloudflare quick tunnel) cho Kiosk điện thoại và email kích hoạt.
#
#   ./scripts/tunnel.sh start    Bật đường hầm + tự giám sát (tự bật lại khi đường hầm chết)
#   ./scripts/tunnel.sh stop     Tắt đường hầm và bộ giám sát
#   ./scripts/tunnel.sh status   Xem trạng thái và link công khai hiện tại
#   ./scripts/tunnel.sh url      In link công khai hiện tại
#
# Mỗi lần đường hầm được bật lại, Cloudflare cấp một link MỚI. Script tự ghi link vào
# ~/.ttdn_public_url và cập nhật tham số hệ thống web.base.url để email kích hoạt /
# đặt lại mật khẩu luôn trỏ đúng địa chỉ đang hoạt động.

cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." || exit 1

CF="${CLOUDFLARED_BIN:-$HOME/.local/bin/cloudflared}"
LOG=/tmp/cloudflared.log
URL_FILE="$HOME/.ttdn_public_url"
PID_FILE=/tmp/ttdn_tunnel_watch.pid
WATCH_LOG=/tmp/ttdn_tunnel_watch.log
CONF=odoo-wsl.conf

conf_value() {
    awk -F= -v key="$1" '$1 ~ "^[ \t]*"key"[ \t]*$" {gsub(/[ \t\r]/, "", $2); print $2; exit}' "$CONF" 2>/dev/null
}
PORT=$(conf_value http_port); PORT=${PORT:-8069}
DB=$(conf_value db_name); DB=${DB:-ttdn_odoo20}

current_url() {
    grep -oE 'https://[a-zA-Z0-9-]+\.trycloudflare\.com' "$LOG" 2>/dev/null | tail -n 1
}

sync_url() {
    local url="$1"
    printf '%s\n' "$url" > "$URL_FILE"
    psql -d "$DB" -Atqc "UPDATE ir_config_parameter SET value = '$url' WHERE key = 'web.base.url'" >/dev/null 2>&1 || true
}

is_healthy() {
    local url="$1" code
    [[ -n $url ]] || return 1
    code=$(curl -s -o /dev/null -m 12 -w '%{http_code}' "$url/web/login" 2>/dev/null)
    [[ $code =~ ^[23][0-9][0-9]$ ]]
}

start_cloudflared() {
    pkill -f "cloudflared tunnel" 2>/dev/null
    sleep 1
    : > "$LOG"
    setsid nohup "$CF" tunnel --no-autoupdate --url "http://127.0.0.1:$PORT" >> "$LOG" 2>&1 < /dev/null &
    local url="" i
    for i in $(seq 1 40); do
        url=$(current_url)
        [[ -n $url ]] && break
        sleep 1
    done
    if [[ -n $url ]]; then
        sync_url "$url"
        echo "$(date '+%F %T') Đường hầm: $url"
    else
        echo "$(date '+%F %T') Không lấy được link công khai từ cloudflared."
    fi
}

watch_loop() {
    echo $$ > "$PID_FILE"
    start_cloudflared
    local fails=0 url
    while true; do
        sleep 30
        url=$(current_url)
        if is_healthy "$url"; then
            fails=0
        else
            fails=$((fails + 1))
            echo "$(date '+%F %T') Kiểm tra đường hầm thất bại ($fails/2)"
            if ((fails >= 2)); then
                start_cloudflared
                fails=0
            fi
        fi
    done
}

watcher_alive() {
    [[ -f $PID_FILE ]] && kill -0 "$(cat "$PID_FILE")" 2>/dev/null
}

case "${1:-status}" in
    _watch)
        watch_loop
        ;;
    start)
        if [[ ! -x $CF ]]; then
            echo "Chưa có cloudflared tại $CF" >&2
            exit 1
        fi
        if watcher_alive; then
            echo "Bộ giám sát đường hầm đã chạy."
        else
            rm -f "$URL_FILE"
            setsid nohup "$0" _watch >> "$WATCH_LOG" 2>&1 < /dev/null &
            for i in $(seq 1 60); do
                [[ -s $URL_FILE ]] && break
                sleep 1
            done
        fi
        "$0" status
        ;;
    stop)
        if [[ -f $PID_FILE ]]; then
            kill "$(cat "$PID_FILE")" 2>/dev/null
            rm -f "$PID_FILE"
        fi
        pkill -f "cloudflared tunnel" 2>/dev/null
        rm -f "$URL_FILE"
        echo "Đã tắt đường hầm."
        ;;
    url)
        cat "$URL_FILE" 2>/dev/null || exit 1
        ;;
    status)
        if watcher_alive; then echo "Bộ giám sát: đang chạy (PID $(cat "$PID_FILE"))"; else echo "Bộ giám sát: đã dừng"; fi
        url=$(cat "$URL_FILE" 2>/dev/null)
        if [[ -n $url ]]; then
            echo "Link công khai: $url"
            if is_healthy "$url"; then echo "Trạng thái: hoạt động"; else echo "Trạng thái: CHƯA truy cập được"; fi
        else
            echo "Link công khai: (chưa có)"
        fi
        ;;
    *)
        echo "Cách dùng: $0 start|stop|status|url" >&2
        exit 2
        ;;
esac
