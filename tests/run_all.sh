#!/usr/bin/env bash
# Регрессия Graphiten: headless-тесты без показа окон на экране пользователя.
#
#   tests/run_all.sh            — прогнать все тесты на КОПИИ src из /tmp
#   tests/run_all.sh step12     — только тесты, в имени которых есть «step12»
#
# HOME/XDG перенаправляются в /tmp, GRAPHITEN_UNIQUE=0, GSETTINGS_BACKEND=memory.
# Приложение и тесты сами НЕ показывают окно пользователю: окна создаются
# невидимыми (register(None)+build_window) или уходят на собственный
# gtk4-broadwayd (если он установлен) — экран пользователя не затрагивается.
# Репозиторий не изменяется: тесты работают с копией src в /tmp.
set -u

REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
FILTER="${1:-}"
WORK="$(mktemp -d /tmp/graphiten-tests.XXXXXX)" || exit 1
cleanup() {
    [ -n "${BROADWAY_PID:-}" ] && kill "$BROADWAY_PID" 2>/dev/null
    [ -n "${BROADWAY_PID:-}" ] && wait "$BROADWAY_PID" 2>/dev/null
    rm -rf "$WORK"
}
trap cleanup EXIT
# Снимаем broadway и временный каталог и при прерывании (Ctrl+C, TERM).
trap 'cleanup; exit 130' INT 2>/dev/null || true
trap 'cleanup; exit 143' TERM 2>/dev/null || true

cp -r "$REPO_DIR/src" "$WORK/src"
export GRAPHITEN_TEST_SRC="$WORK/src"
export GRAPHITEN_TEST_REPO="$REPO_DIR"
export GRAPHITEN_UNIQUE=0
export GSETTINGS_BACKEND=memory
export GTK_A11Y=none

# Собственный broadway-дисплей. Без него тесты НЕ запускаем: окна в тестах
# вызывают present(), и на реальном WAYLAND_DISPLAY окно могло бы на мгновение
# показаться пользователю. Экран пользователя не затрагивается.
if ! command -v gtk4-broadwayd >/dev/null 2>&1; then
    echo "ОШИБКА: не найден gtk4-broadwayd — тесты не будут запускаться на реальном дисплее." >&2
    echo "  Установите: sudo apt install libgtk-4-1 (пакет содержит gtk4-broadwayd)" >&2
    exit 2
fi
# Свободный порт для broadway (проверяем, что не занят другим процессом).
BDISPLAY=""
for _try in 1 2 3 4 5 6 7 8 9 10; do
    PORT=$(( 20000 + RANDOM % 2000 ))
    if ! (exec 3<>/dev/tcp/127.0.0.1/"$PORT") 2>/dev/null; then
        BDISPLAY=":$PORT"
        break
    fi
done
if [ -z "$BDISPLAY" ]; then
    echo "ОШИБКА: не найден свободный порт для broadway" >&2
    exit 2
fi
gtk4-broadwayd --port="$PORT" "$BDISPLAY" >"$WORK/broadwayd.log" 2>&1 &
BROADWAY_PID=$!
# ждём, пока broadway начнёт слушать порт (до 3 с)
for _i in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15; do
    if (exec 3<>/dev/tcp/127.0.0.1/"$PORT") 2>/dev/null; then break; fi
    sleep 0.2
done
export GDK_BACKEND=broadway BROADWAY_DISPLAY="$BDISPLAY"

run_one() { # имя_файла [аргумент]
    local file="$1" arg="${2:-}" name home out rc
    name="$(basename "$file" .py)"
    home="$WORK/home_$name${arg:+_$arg}"
    mkdir -p "$home"
    out="$(HOME="$home" XDG_DATA_HOME="$home/.local/share" XDG_CONFIG_HOME="$home/.config" \
        XDG_CACHE_HOME="$home/.cache" XDG_STATE_HOME="$home/.local/state" \
        timeout 240 python3 "$file" ${arg:+$arg} 2>&1)"
    rc=$?
    local summary
    summary="$(printf '%s\n' "$out" | tail -1)"
    if [ $rc -eq 0 ]; then
        echo "PASS  $name ${arg:+($arg)} — $summary"
    else
        echo "FAIL  $name ${arg:+($arg)} (rc=$rc) — $summary"
        printf '%s\n' "$out" | grep -E "^FAIL|FAILED|Traceback|Error" | head -8 | sed 's/^/      /'
        FAILED=$((FAILED + 1))
    fi
    TOTAL=$((TOTAL + 1))
}

TOTAL=0
FAILED=0
for f in "$REPO_DIR"/tests/step*.py; do
    [ -f "$f" ] || continue
    name="$(basename "$f")"
    case "$name" in
        *"$FILTER"*) ;;
        *) continue ;;
    esac
    case "$name" in
        step5_scan.py) run_one "$f" startup; run_one "$f" window ;;
        *) run_one "$f" ;;
    esac
done
# smoke-импорт монолита (если собран)
if [ -f "$REPO_DIR/Graphiten" ] && [ -z "$FILTER" ]; then
    home="$WORK/home_smoke"; mkdir -p "$home"
    out="$(HOME="$home" XDG_DATA_HOME="$home/.local/share" XDG_CONFIG_HOME="$home/.config" \
        XDG_CACHE_HOME="$home/.cache" GSETTINGS_BACKEND=memory GRAPHITEN_UNIQUE=0 \
        timeout 60 python3 "$REPO_DIR/tests/smoke_bundle.py" "$REPO_DIR/Graphiten" 2>&1)"
    rc=$?
    TOTAL=$((TOTAL + 1))
    if [ $rc -eq 0 ]; then echo "PASS  smoke_bundle — $(printf '%s\n' "$out" | tail -1)"; else echo "FAIL  smoke_bundle"; FAILED=$((FAILED + 1)); fi
fi

echo "----"
echo "Итого: $((TOTAL - FAILED))/$TOTAL PASS"
[ "$FAILED" -eq 0 ]
