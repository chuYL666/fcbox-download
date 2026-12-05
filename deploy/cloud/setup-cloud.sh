#!/usr/bin/env bash
# ============================================================
# 在 WorkBuddy 云电脑上重建「丰巢下载站 + 运维通」两个项目
#
# 用法（先 cd 到本包所在目录）:
#   bash setup-cloud.sh                    # 装到 $HOME/fcbox
#   bash setup-cloud.sh /data/fcbox        # 指定根目录
#   bash setup-cloud.sh --download         # 顺带联网下载 JDK17 + apktool
#   bash setup-cloud.sh --tools /tmp/apk-tools.tar.gz   # 从工具链压缩包安装
#
# 它会做：装 SSH key / 签名密钥 → clone 两个仓库 → 装工具链 →
#        装 python 依赖 → 写 env.sh → 自检
# 它不会做：企业微信扫码授权（必须人工）、站点发布（必须由 WorkBuddy 调用）
# ============================================================
set -euo pipefail

ROOT="${HOME}/fcbox"
TOOLS_SRC=""
DOWNLOAD=0
GITEE_SITE="https://gitee.com/CHUYONGLIN/fcbox-download.git"
GITEE_APP="https://gitee.com/CHUYONGLIN/fcbox-catalog-app.git"
GH_SSH="git@github.com:chuYL666/fcbox-download.git"
HERE="$(cd "$(dirname "$0")" && pwd)"

while [ $# -gt 0 ]; do
  case "$1" in
    --tools) TOOLS_SRC="${2:?--tools 需要压缩包路径}"; shift 2 ;;
    --download) DOWNLOAD=1; shift ;;
    -h|--help) sed -n '2,18p' "$0"; exit 0 ;;
    *) ROOT="$1"; shift ;;
  esac
done

SITE="$ROOT/fcbox-download-site"
APP="$ROOT/fcbox-catalog-app"
TOOLS="$ROOT/apk-tools"

say()  { printf '\n\033[1;36m== %s\033[0m\n' "$*"; }
ok()   { printf '\033[1;32m   ✓ %s\033[0m\n' "$*"; }
warn() { printf '\033[1;33m   ! %s\033[0m\n' "$*"; }
die()  { printf '\033[1;31m   ✗ %s\033[0m\n' "$*" >&2; exit 1; }

# ---------- 0. 环境检查 ----------
say "0/7 环境检查"
command -v git >/dev/null || die "缺少 git"
command -v bash >/dev/null || die "缺少 bash"
PYBIN="$(command -v python3 || command -v python || true)"
[ -n "$PYBIN" ] || die "缺少 python3"
ok "git $(git --version | awk '{print $3}')  /  $PYBIN"
mkdir -p "$ROOT" "$HOME/.ssh"
chmod 700 "$HOME/.ssh" 2>/dev/null || true

# ---------- 1. 密钥 ----------
say "1/7 安装密钥（SSH 私钥 + 签名 keystore）"
if [ -f "$HERE/secrets/fcbox_gh" ]; then
  install -m 600 "$HERE/secrets/fcbox_gh" "$HOME/.ssh/fcbox_gh"
  ok "SSH 私钥已就位：~/.ssh/fcbox_gh"
  grep -q "^github.com" "$HOME/.ssh/known_hosts" 2>/dev/null || \
    ssh-keyscan -H github.com >> "$HOME/.ssh/known_hosts" 2>/dev/null
  ok "github.com 主机指纹已加入 known_hosts"
else
  warn "没有 secrets/fcbox_gh —— 推送 GitHub 会失败，需要单独传这个文件"
fi

# ---------- 2. 代码 ----------
say "2/7 拉取代码"
if [ -d "$SITE/.git" ]; then
  ok "站点仓库已存在，跳过 clone"
else
  git clone "$GITEE_SITE" "$SITE" && ok "站点仓库已 clone（来源：码云）"
fi
cd "$SITE"
git remote get-url origin-gh >/dev/null 2>&1 || git remote add origin-gh "$GH_SSH"
if [ -f "$HOME/.ssh/fcbox_gh" ] && \
   GIT_SSH_COMMAND="ssh -i $HOME/.ssh/fcbox_gh -o StrictHostKeyChecking=no -o ConnectTimeout=10" \
   ssh -T git@github.com 2>&1 | grep -q "successfully authenticated"; then
  if git fetch origin-gh main --quiet 2>/dev/null; then
    git reset --hard origin-gh/main >/dev/null
    ok "已按 GitHub 最新提交对齐（码云镜像可能落后）"
  fi
else
  warn "GitHub SSH 未连通，暂时使用码云版本（功能可用，推送需修好 key）"
fi

if [ -d "$APP/.git" ]; then
  ok "App 仓库已存在，跳过 clone"
else
  git clone "$GITEE_APP" "$APP" && ok "App 仓库已 clone（来源：码云）"
fi

# ---------- 3. 签名密钥 ----------
say "3/7 放置签名密钥"
if [ -f "$HERE/secrets/keystore.jks" ]; then
  cp "$HERE/secrets/keystore.jks" "$APP/keystore.jks"
  ok "keystore.jks 已放入 App 目录（不进 git，丢了就没法覆盖更新）"
elif [ -f "$APP/keystore.jks" ]; then
  ok "App 目录已有 keystore.jks"
else
  warn "缺少 keystore.jks —— 编译会失败，必须从原机器拷过来"
fi

# ---------- 4. 工具链 ----------
say "4/7 工具链（JDK17 + apktool）"
usable_tools() {
  [ -f "$TOOLS/apktool.jar" ] || return 1
  [ -n "$(find "$TOOLS" -maxdepth 1 -type d -name 'jdk*' 2>/dev/null | head -1)" ] || return 1
  return 0
}
if usable_tools; then
  ok "工具链已就绪：$TOOLS"
elif [ -n "$TOOLS_SRC" ] && [ -f "$TOOLS_SRC" ]; then
  mkdir -p "$TOOLS"; tar -xzf "$TOOLS_SRC" -C "$TOOLS"
  ok "已从 $TOOLS_SRC 解压"
elif [ -f "$HERE/apk-tools.tar.gz" ]; then
  mkdir -p "$TOOLS"; tar -xzf "$HERE/apk-tools.tar.gz" -C "$TOOLS"
  ok "已从本包内 apk-tools.tar.gz 解压"
elif [ "$DOWNLOAD" = "1" ]; then
  mkdir -p "$TOOLS"
  OS="linux"; ARCH="x64"
  case "$(uname -s)" in
    Darwin*) OS="mac" ;;
    MINGW*|MSYS*|CYGWIN*) OS="windows" ;;
  esac
  echo "   下载 apktool 2.9.3 ..."
  curl -fL --retry 2 --connect-timeout 20 -o "$TOOLS/apktool.jar" \
    "https://github.com/iBotPeaches/Apktool/releases/download/v2.9.3/apktool_2.9.3.jar" \
    || die "apktool 下载失败（GitHub 不通时请手动拷 apktool.jar）"
  echo "   下载 JDK 17 ..."
  curl -fL --retry 2 --connect-timeout 20 -o "$TOOLS/jdk.tar.gz" \
    "https://api.adoptium.net/v3/binary/latest/17/ga/${OS}/${ARCH}/jdk/hotspot/normal/eclipse" \
    || die "JDK 下载失败（可手动拷 jdk 目录）"
  tar -xzf "$TOOLS/jdk.tar.gz" -C "$TOOLS"
  mv "$TOOLS"/jdk-17* "$TOOLS/jdk-17" 2>/dev/null || true
  rm -f "$TOOLS/jdk.tar.gz"
  chmod +x "$TOOLS/jdk-17/bin/"* 2>/dev/null || true
  ok "工具链下载完成"
else
  warn "没有工具链，编译 App 会失败。三种补齐方式任一："
  warn "  ① 从原机器拷整个 apk-tools 目录到 $TOOLS"
  warn "  ② 拷 apk-tools.tar.gz 到本包目录后重跑"
  warn "  ③ 重跑并加 --download"
fi

# ---------- 5. python 依赖 ----------
say "5/7 Python 依赖（androguard，读 versionCode 用）"
if "$PYBIN" -c "import androguard" 2>/dev/null; then
  ok "androguard 已安装"
else
  "$PYBIN" -m pip install --quiet androguard 2>/dev/null \
    && ok "androguard 已安装" \
    || warn "androguard 装不上（不阻断：publish.sh 会降级，version.json 里 versionCode 可能为空）"
fi

# ---------- 6. env.sh ----------
say "6/7 写环境变量文件"
cat > "$ROOT/env.sh" <<EOF
# 由 setup-cloud.sh 生成，脚本自动 source
export FCBOX_APP_DIR="$APP"
export FCBOX_SITE_DIR="$SITE"
export APK_TOOLS="$TOOLS"
export FCBOX_PY="$PYBIN"
export GIT_SSH_COMMAND="ssh -i \$HOME/.ssh/fcbox_gh -o StrictHostKeyChecking=no"
EOF
ok "$ROOT/env.sh"

# ---------- 7. 自检 ----------
say "7/7 自检"
( cd "$APP" && bash tools/fp.sh >/dev/null 2>&1 && ok "内容指纹脚本正常" || warn "fp.sh 异常" )
( cd "$APP" && bash tools/sync.sh --dry 2>&1 | tail -4 ) || warn "sync.sh --dry 异常"
if command -v wecom-cli >/dev/null 2>&1; then
  ST="$(wecom-cli auth show --status 2>&1 | tail -1)"
  case "$ST" in
    *authorized*) ok "企业微信授权：$ST" ;;
    *) warn "企业微信授权未就绪（$ST）→ 需要人工执行 wecom-cli auth init 扫码" ;;
  esac
else
  warn "没有 wecom-cli → 数据同步无法联网拉文档，先装好 WorkBuddy 的企业微信连接器"
fi

cat <<EOF

────────────────────────────────────────────────
 安装完成，根目录：$ROOT
   $SITE
   $APP
   $TOOLS
   环境变量：source $ROOT/env.sh

 每天跑一次：
   bash $HERE/daily-sync.sh
 或交给 WorkBuddy 的定时任务（能自动做「发布站点」这一步）

 还差一件人工的事：企业微信扫码授权
   wecom-cli auth init
────────────────────────────────────────────────
EOF
