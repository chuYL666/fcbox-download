#!/usr/bin/env bash
# 本机跑：把 APK 工具链（JDK17 + apktool + 平台 jar，约 472MB）压成一个包
#   bash pack-tools.sh
# 产出 apk-tools.tar.gz（约 180MB），传到云电脑后：
#   bash setup-cloud.sh --tools /path/to/apk-tools.tar.gz
# 如果云电脑能联网，也可以不打包：setup-cloud.sh --download
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
TOOLS="${APK_TOOLS:-C:/Users/储/WorkBuddy/2026-10-28-19-38-57/tools}"
[ -f "$TOOLS/apktool.jar" ] || { echo "找不到工具链：$TOOLS" >&2; exit 1; }

echo "打包中（$TOOLS）..."
( cd "$TOOLS" && tar -czf "$HERE/apk-tools.tar.gz" . )
echo "已生成：$HERE/apk-tools.tar.gz"
du -h "$HERE/apk-tools.tar.gz"
