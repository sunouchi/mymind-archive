#!/bin/bash
# launchd が毎日呼ぶ入口。backup.py を 1 回動かし、その終了コードで終わる。
#
# ~/.config/mymind-archive/hook.sh があれば、先に読み込む。実行の記録をほかの場所にも残す、
# 終わりに通知を出す（trap ... EXIT）など、その Mac だけの前後の仕事を書くところ。
set -u

REPO="$(cd "$(dirname "$0")/.." && pwd)"
HOOK="${MYMIND_ARCHIVE_CONFIG_DIR:-$HOME/.config/mymind-archive}/hook.sh"
# shellcheck source=/dev/null
[ -f "$HOOK" ] && . "$HOOK"

# exec にはしない（hook.sh の trap が動かなくなるため）
"${PYTHON:-/usr/bin/python3}" "$REPO/backup.py" "$@"
