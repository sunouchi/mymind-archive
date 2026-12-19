#!/bin/bash
# launchd の登録を外す。データ・設定・API キーはそのまま残る。
# 名前を変えて登録したなら、同じ MYMIND_ARCHIVE_LABEL を付けて動かす。
set -euo pipefail
LABEL="${MYMIND_ARCHIVE_LABEL:-local.mymind-archive}"
launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
rm -f "$HOME/Library/LaunchAgents/$LABEL.plist"
echo "登録を外しました (データはそのままです)"
