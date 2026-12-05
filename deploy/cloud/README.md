# 搬到 WorkBuddy 云电脑 —— 操作手册

## 先说清楚这三件事

1. **云电脑是另一台机器**，和本机（储redmibook）磁盘不互通。切换设备不会把文件带过去，
   所以"搬"的正确姿势是：**代码走 git 重新 clone，只有两三个小文件需要手工带**。
2. 两个仓库都已经有远端：站点 `gitee/CHUYONGLIN/fcbox-download` + `github/chuYL666/fcbox-download`，
   App `gitee/CHUYONGLIN/fcbox-catalog-app`。所以代码本身**不需要拷贝**，clone 即可。
3. **每日自动发版必须由 WorkBuddy 的任务来跑**，不能用纯 cron——因为最后一步
   「发布 WorkBuddy 站点」要走 MCP 工具（脚本调不到）。

## 需要手工带过去的只有 3 样

| 文件 | 为什么不能省 | 大小 |
|---|---|---|
| `keystore.jks` | 签名密钥，没进 git（有 .gitignore）。不带就无法覆盖更新已发布 App | 2.7 KB |
| `~/.ssh/fcbox_gh` | 推 GitHub 用的私钥（本机 https 直连被封，必须 SSH） | 400 B |
| APK 工具链 | JDK17 + apktool + 平台 jar，用来编译 App | 472 MB |

前两个用 `bash pack-secrets.sh` 打成一个几 KB 的小包；工具链看云电脑能不能联网（见下）。

## 步骤

### 第 1 步：在本机打两个包（可选）

```bash
cd cloud-migrate
bash pack-secrets.sh     # 几 KB，必做
bash pack-tools.sh       # 约 180MB，云电脑能联网就不用打
```

### 第 2 步：切到云电脑

在 WorkBuddy 里「选择设备 → 云电脑」，新开一个对话（**这个对话才是真正在云电脑上跑的**，
当前这个对话绑在本机）。

### 第 3 步：在云电脑上传包、跑安装

把 `cloud-migrate/` 整个目录（含 `fcbox-secrets.tar.gz`）传上去，然后：

```bash
cd cloud-migrate
tar -xzf fcbox-secrets.tar.gz            # 解出 secrets/keystore.jks 和 secrets/fcbox_gh
bash setup-cloud.sh                      # 默认装到 ~/fcbox
# 没有工具链压缩包时：
bash setup-cloud.sh --download           # 联网下 JDK17 + apktool，最省事
```

安装脚本会依次完成：装 SSH key 与 keystore → clone 两个仓库（码云优先，再按 GitHub 最新提交对齐）
→ 装工具链 → 装 androguard → 写 `~/fcbox/env.sh` → 自检。

### 第 4 步：企业微信授权（唯一必须人做的事）

```bash
wecom-cli auth init        # 出二维码，手机企微扫码
wecom-cli auth show --status   # 应返回 authorized
```

> 授权是**按设备**的，本机授权不会跟着账号过去。不授权就拉不到文档，同步第 1 步就会失败。

### 第 5 步：验收

```bash
cd ~/fcbox/fcbox-download-site && python3 scripts/sync_data.py --check; echo "rc=$?"
# rc=0 说明能拉到文档、且内容和线上一致
```

### 第 6 步：挂每日任务

推荐在云电脑的 WorkBuddy 里建一个和现在这条一样的定时任务（每天 09:00），
prompt 用同一条即可——只有它能完成「发布站点」。

想先用脚本跑通全链路（不含发布）：

```bash
bash cloud-migrate/daily-sync.sh
# 0=无变化 / 20=有变化已完成待发布 / 1=同步失败
```

要挂 cron 的话（脚本会写 `cloud-migrate/.pending-deploy` 标记，供助手发现待发布）：

```cron
0 9 * * * cd /path/to/cloud-migrate && bash daily-sync.sh >> ~/fcbox/sync.log 2>&1
```

## 已验证的本机改造（为了跨机器能跑）

`fcbox-catalog-app/tools/` 下 4 个脚本原来写死了本机绝对路径，现已改成**环境变量可覆盖**，
本机行为完全不变（默认值仍是原路径）：

| 变量 | 作用 | 云电脑上由 `env.sh` 设置 |
|---|---|---|
| `FCBOX_APP_DIR` | App 项目目录 | `~/fcbox/fcbox-catalog-app` |
| `FCBOX_SITE_DIR` | 站点项目目录 | `~/fcbox/fcbox-download-site` |
| `APK_TOOLS` | 工具链目录（JDK/apktool） | `~/fcbox/apk-tools` |
| `FCBOX_JAVA_HOME` | JDK 目录（可选覆盖） | 自动探测 |
| `FCBOX_PY` | python 解释器 | 探测到的 python3 |

另外 `build.sh` 里 `java/java.exe`、`javac`、`jarsigner` 也改成自动探测，
所以 Windows 云电脑和 Linux 云电脑都能直接用。

## 已知坑

- **两个仓库必须同级**：`gen_site.py` 通过 `../fcbox-download-site/data.js` 读站点数据，
  所以 `fcbox-download-site` 和 `fcbox-catalog-app` 一定要放在同一个父目录下（脚本已保证）。
- **GitHub https 被封**：推送只能用 `GIT_SSH_COMMAND="ssh -i ~/.ssh/fcbox_gh ..."`，`env.sh` 已导出。
- **keystore 丢失** = 无法覆盖更新已发布 App，签名变了用户必须卸载重装，务必带过去。
- **首次发版会 +1**：云电脑上 `dist/` 是空的，`sync.sh` 找不到"上一版 APK"就会判定需要发版，
  第一次跑必然会出一版（正常）。
- **站点目录有 13MB 安装包**，部署健康检查可能 60s 超时误报 `SITES_START_FAILED`，
  用 curl 核对 `build.json` 的 build 号与 `app/version.json` 的 version/md5 即可判定真实结果。
- 云电脑上如果 `androguard` 装不上，`version.json` 的 `versionCode` 会是空字符串——不影响下载，但建议装上。
- 工具链里没有 `sdk/android-11/android.jar` 时，`build.sh` 会复用上一版 APK 的 `classes.dex`。
  **只改内置清单/资源时安全；一旦改了 Java 代码就必须补 sdk，否则新代码不会生效。**
