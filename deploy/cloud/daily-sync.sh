#!/usr/bin/env bash
# ============================================================
# 每日同步（数据 → 构建号 → App 发版 → 提交推送）
#
#   bash daily-sync.sh          # 正常跑
#   bash daily-sync.sh --no-app # 只同步站点，不发版 App
#
# 退出码：0 无变化 / 20 有变化且已完成（但站点发布仍需 WorkBuddy 调） /
#         1 同步失败 / 2 环境未就绪
#
# 注意：最后一步「发布 WorkBuddy 站点」脚本做不了（要走 MCP），
#       留给 WorkBuddy 的定时任务；脚本只在有变化时写一个标记文件。
# ============================================================
set -uo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
# env.sh 由 setup-cloud.sh 写在安装根目录，默认 ~/fcbox/env.sh；也可用 FCBOX_ENV 指定
ENVF="${FCBOX_ENV:-$HOME/fcbox/env.sh}"
[ -f "$ENVF" ] || ENVF="$HERE/../env.sh"
[ -f "$ENVF" ] || { echo "找不到 env.sh（试过 ~/fcbox/env.sh 与 $HERE/../env.sh），先跑 setup-cloud.sh"; exit 2; }
# shellcheck disable=SC1090
. "$ENVF"

SITE="${FCBOX_SITE_DIR:?}"; APP="${FCBOX_APP_DIR:?}"; PY="${FCBOX_PY:-python3}"
DO_APP=1; [ "${1:-}" = "--no-app" ] && DO_APP=0
DATE="$(date '+%Y-%m-%d %H:%M')"

say()  { printf '\n\033[1;36m== %s\033[0m\n' "$*"; }
ok()   { printf '\033[1;32m   ✓ %s\033[0m\n' "$*"; }
warn() { printf '\033[1;33m   ! %s\033[0m\n' "$*"; }

cd "$SITE" || exit 2

# ---------- 1. 拉数据 ----------
say "1/4 从企业微信文档同步数据"
OUT="$("$PY" scripts/sync_data.py 2>&1)"; RC=$?
echo "$OUT" | tail -5
STATS="$(echo "$OUT" | grep -o '[0-9]* 类应用 / [0-9]* 个场景 / [0-9]* 个安装包' | head -1)"

if [ "$RC" = "1" ]; then
  say "同步失败"
  ST="$(wecom-cli auth show --status 2>&1 | tail -1 || echo unknown)"
  echo "   wecom-cli 授权状态：$ST"
  if echo "$ST" | grep -qi unauthorized; then
    echo "   → 需要在云电脑上执行：wecom-cli auth init  然后扫码"
  else
    echo "   → 本地授权正常，通常是企微侧机器人「文档」权限过期，需创建者重新授权；重试无意义"
  fi
  exit 1
fi

if [ "$RC" = "0" ]; then
  say "本次无变化"
  echo "   $STATS"
  git checkout -- data.js data/snapshot.json 2>/dev/null || true
  exit 0
fi

[ "$RC" = "10" ] || { echo "未知退出码 $RC"; exit 1; }
ok "数据有变化：$STATS"

# ---------- 2. 构建号 ----------
say "2/4 刷新构建号"
STAMP="$("$PY" scripts/stamp.py 2>&1 | tail -1)"
BUILD="$(echo "$STAMP" | sed -n 's/.*build=\([0-9]*\).*/\1/p')"
[ -n "$BUILD" ] || { echo "stamp.py 异常：$STAMP"; exit 1; }
ok "build=$BUILD"

# ---------- 3. App 发版 ----------
VER=""; VCODE=""
if [ "$DO_APP" = "1" ]; then
  say "3/4 重建 App 内置清单并发版"
  APP_OUT="$( cd "$APP" && bash tools/sync.sh 2>&1 )"; APP_RC=$?
  echo "$APP_OUT" | tail -6
  if echo "$APP_OUT" | grep -q "App 不用重新发版"; then
    warn "本次变化没进 App 清单，跳过 App 发版"
  elif [ "$APP_RC" != "0" ]; then
    warn "App 发版失败（站点照常发布，App 下次再补）"
  else
    VER="$(echo "$APP_OUT" | sed -n 's/.*内容已更新为 v\([0-9.]*\).*/\1/p' | tail -1)"
    [ -n "$VER" ] && VCODE="$(sed -n 's/.*"versionCode": *"\([0-9]*\)".*/\1/p' "$SITE/app/version.json")"
    ok "App v${VER:-?} (versionCode ${VCODE:-?}) 已发布到固定地址"
  fi
else
  say "3/4 已按 --no-app 跳过 App 发版"
fi

# ---------- 4. 提交推送 ----------
say "4/4 提交并推送站点"
cd "$SITE"
git add -A
if git diff --cached --quiet; then
  warn "没有可提交的内容"
else
  MSG="同步文档数据（${DATE%% *}）并刷新构建号 ${BUILD}"
  [ -n "$VER" ] && MSG="$MSG，附 App v$VER"
  git -c user.name=chu -c user.email=chu@local commit -q -m "$MSG" && ok "已提交：$MSG"
  if GIT_SSH_COMMAND="ssh -i $HOME/.ssh/fcbox_gh -o StrictHostKeyChecking=no" \
       git push origin main 2>&1 | tail -2; then
    ok "已推送 GitHub（Pages 镜像会随之更新）"
  else
    warn "GitHub 推送失败，检查 ~/.ssh/fcbox_gh"
  fi
  GIT_TERMINAL_PROMPT=0 git push gitee main >/dev/null 2>&1 \
    && ok "已同步码云镜像" || warn "码云镜像同步失败（不影响 GitHub）"
fi

# ---------- 收尾 ----------
printf 'build=%s\napp=%s\nstats=%s\ntime=%s\n' "$BUILD" "${VER:-none}" "${STATS:-}" "$DATE" > "$HERE/.last-sync"
touch "$HERE/.pending-deploy"

say "完成 —— 还差「发布站点」这一步"
cat <<EOF
   build : $BUILD
   app   : ${VER:-本次未发版}
   数据  : ${STATS:-}
   下一步: 在 WorkBuddy 里让助手调用站点发布（directory=$SITE,
           domainPrefix=fcbox-apk-center），发布后核对：
           $PY $APP/tools/check_deploy.py ${VER:-}
EOF
exit 20
