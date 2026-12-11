#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
数据桥：读企业微信文档 → 推到 gitee 的 data-src 分支（给云端用）

    python scripts/push-data-bridge.py

只做三件事：
  1. 用 wecom-cli 拉企业微信那份清单（复用 sync_data.py 的取数逻辑）
  2. 校验数据非空
  3. 推到 origin 的 data-src 分支（不动工作区、不动 main、不打包、不发版）

设计说明：
  data-src 用独立孤儿分支存放单个文件 raw_gui.json，
  通过 git hash-object / mktree / commit-tree 直接造提交后 force-push，
  全程不切换分支、不产生工作区改动，因此不会和云端的发版提交冲突。

退出码：0 = 已推送（或数据无变化）/ 1 = 失败
"""
import json
import os
import subprocess
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BRANCH = "data-src"
FILE_IN_BRANCH = "raw_gui.json"

sys.path.insert(0, os.path.join(ROOT, "scripts"))


def log(msg):
    print(msg, flush=True)


def git(*args, input_text=None, check=False):
    """在仓库根目录执行 git 命令。"""
    p = subprocess.run(
        ["git"] + list(args),
        cwd=ROOT,
        input=input_text,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if check and p.returncode != 0:
        raise RuntimeError("git %s 失败: %s" % (" ".join(args), (p.stderr or p.stdout).strip()))
    return p


def main():
    use_cache = "--from-cache" in sys.argv
    if use_cache:
        log("[1/4] 使用本地缓存 data/raw_gui.json（--from-cache）")
        path = os.path.join(ROOT, "data", "raw_gui.json")
        if not os.path.exists(path):
            log("   找不到 %s" % path)
            return 1
        with open(path, encoding="utf-8") as f:
            payload = json.load(f)
    else:
        log("[1/4] 拉取企业微信文档 ...")
        try:
            import sync_data  # noqa
            payload = sync_data.fetch_cells()
        except Exception as exc:  # noqa: BLE001
            log("   拉取失败: %s" % exc)
            log("   常见原因：本机 wecom-cli 授权失效，请先在客户端重新连接企业微信")
            return 1

    # 校验，避免把坏数据推上去污染云端
    cells = (payload or {}).get("cells")
    if not isinstance(cells, list) or len(cells) < 10:
        log("   数据异常：cells 行数不足，放弃推送")
        return 1
    n_cells = sum(len(r) for r in cells)
    if n_cells < 60:
        log("   数据异常：仅 %d 个单元格，疑似空表，放弃推送" % n_cells)
        return 1
    log("   OK：%d 行 / %d 个非空位" % (len(cells), n_cells))

    body = json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=1)
    log("[2/4] 与云端 data-src 现有内容比对 ...")
    git("fetch", "--depth", "1", "origin", BRANCH)  # 首次不存在会失败，忽略
    old = git("show", "FETCH_HEAD:%s" % FILE_IN_BRANCH)
    if old.returncode == 0:
        try:
            old_body = json.dumps(json.loads(old.stdout), ensure_ascii=False, sort_keys=True, indent=1)
        except Exception:  # noqa: BLE001
            old_body = None
        if old_body == body:
            log("   内容完全一致，无需推送")
            log("完成：企业微信文档无变化")
            return 0
        log("   内容有差异，准备推送")
    else:
        log("   data-src 分支首次创建")

    log("[3/4] 生成 data-src 提交 ...")
    tmp = os.path.join(ROOT, ".bridge-raw.tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(body)
    try:
        blob = git("hash-object", "-w", tmp, check=True).stdout.strip()
        tree = git("mktree", input_text="100644 blob %s\t%s\n" % (blob, FILE_IN_BRANCH),
                   check=True).stdout.strip()
        msg = "数据桥：企业微信清单快照 %s" % datetime.now().strftime("%Y-%m-%d %H:%M")
        commit = git("-c", "user.name=fcbox-bridge", "-c", "user.email=bridge@fcbox.local",
                     "commit-tree", tree, "-m", msg, check=True).stdout.strip()
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass
    log("   commit=%s" % commit[:8])

    log("[4/4] 推送到 origin/%s ..." % BRANCH)
    p = git("push", "-f", "origin", "%s:refs/heads/%s" % (commit, BRANCH))
    if p.returncode != 0:
        log("   推送失败: %s" % (p.stderr or p.stdout).strip()[:300])
        return 1

    log("完成：数据已推到 origin/%s，云端每日任务会自动取用" % BRANCH)
    return 0


if __name__ == "__main__":
    sys.exit(main())
