#!/usr/bin/env bash
# 本机跑：把云电脑必须的两个敏感文件打成小包（几 KB）
#   bash pack-secrets.sh
# 产出 fcbox-secrets.tar.gz，通过聊天/资料库传到云电脑，解压到本包目录的 secrets/ 下即可
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
SRC_ROOT="${1:-C:/Users/储/WorkBuddy/2026-11-22-20-59-01}"
APP="$SRC_ROOT/fcbox-catalog-app"

mkdir -p "$HERE/secrets"
[ -f "$APP/keystore.jks" ] || { echo "找不到 $APP/keystore.jks" >&2; exit 1; }
cp "$APP/keystore.jks" "$HERE/secrets/keystore.jks"
[ -f "$HOME/.ssh/fcbox_gh" ] && cp "$HOME/.ssh/fcbox_gh" "$HERE/secrets/fcbox_gh" || \
  echo "警告：没有 ~/.ssh/fcbox_gh，云电脑将无法推送 GitHub" >&2

( cd "$HERE" && tar -czf fcbox-secrets.tar.gz secrets )
echo "已生成：$HERE/fcbox-secrets.tar.gz"
ls -l "$HERE/fcbox-secrets.tar.gz"
