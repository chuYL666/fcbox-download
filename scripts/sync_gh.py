"""把 GitHub 账号下的仓库 / Release 同步成下载站「GitHub 软件」板块的数据。

产物：
  gh.js           页面运行时读取（window.GHDATA）
  data/gh.json    同一份数据的纯 JSON 备份，方便 diff

站内镜像：把安装包放进 gh/ 目录（文件名与 Release 资产名一致），
脚本会自动识别、算 sha256，页面上该文件就显示「本站高速下载」；
没有对应本地文件的资产只给 GitHub 直链。

用法：
    python scripts/sync_gh.py               # 生成数据
    python scripts/sync_gh.py --check       # 只打印将要写入的内容摘要

Token 从 git credential 里取，取不到就用匿名（60 次/小时，够用）。
"""
import hashlib
import io
import json
import os
import subprocess
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MIRROR_DIR = os.path.join(ROOT, 'gh')
USER = 'chuYL666'

# 明确不上站的仓库（用户 2026-11-29 要求）：Mihome-PC 不镜像、OES-NPU 不放网页
EXCLUDED = ['Mihome-PC', 'OES-NPU']

# 展示名 / 平台 / 备注：GitHub 描述里常带一长串说明，卡片上要短标题
TITLES = {
    'MiHome-win': '米家桌面版',
    'mijia-win': '米家桌面版',
    '-TV': '番茄 TV',
    'AVBox': 'AVBox（TVBox 改版）',
    'hongguo-player': '红果短剧电脑版',
    'iDuanJu': 'i短剧',
    'novel-sound': '什锦铺',
    'aerial-tv': 'Aerial TV 桌面',
    'gkd': 'GKD 跳广告',
    'fcbox-download': '丰巢软件下载站',
    'fujun309.github.io': '个人主页',
    'Mihome-PC': 'MijiaDesk 定制版',
    'OES-NPU': 'OES 飞牛 NPU 固件',
}

PLATFORMS = {
    'MiHome-win': ['Windows'],
    'mijia-win': ['Windows'],
    '-TV': ['Android TV'],
    'AVBox': ['Android TV'],
    'hongguo-player': ['Windows', 'macOS'],
    'iDuanJu': ['iOS', 'Android'],
    'novel-sound': ['Android', 'Windows', 'macOS'],
    'aerial-tv': ['Android TV'],
    'gkd': ['Android', 'Windows'],
    'fcbox-download': ['Web'],
    'fujun309.github.io': ['Web'],
    'Mihome-PC': ['Windows'],
    'OES-NPU': ['飞牛 OS'],
}

# 仓库级备注（卡片副标题下方的一行灰字）
NOTES = {
    'iDuanJu': 'iOS / Android 双端，安装包由原作者发布',
    'novel-sound': '小说 / 短剧 / 漫剧 / 听书 / 漫画聚合，三端安装包由原作者发布',
    'aerial-tv': '电视桌面，分完整版 / 守护版 / 老电视精简版',
    'gkd': '安卓自动跳过开屏广告，附 Windows 版',
}

# 只认这些后缀的附件当软件包：校验清单（SHA256SUMS 这种没后缀的）、说明文件、
# 构建产物一律不上站，免得卡片里混进用户根本装不了的东西
PKG_EXT = (
    '.zip', '.7z', '.rar', '.tar.gz', '.tgz',
    '.exe', '.msi', '.dmg', '.pkg', '.appimage',
    '.apk', '.ipa', '.fpk', '.deb', '.rpm', '.iso', '.img', '.bin',
)

# 构建产物、符号表之类，用户装了也没用（gkd 的 *.outputs.zip 就是）
SKIP_ASSET_PART = ('.outputs.', 'outputs.zip', 'symbols', '-dsym')

EXT_KIND = [
    ('.zip', '压缩包'), ('.7z', '压缩包'), ('.rar', '压缩包'),
    ('.exe', '安装程序'), ('.msi', '安装程序'), ('.dmg', '磁盘映像'),
    ('.apk', '安卓安装包'), ('.ipa', 'iOS 安装包'),
    ('.fpk', '飞牛应用包'), ('.pkg', '安装包'), ('.appimage', 'AppImage'),
    ('.deb', 'deb 包'), ('.rpm', 'rpm 包'), ('.iso', '镜像'), ('.img', '镜像'),
]


def is_pkg(name):
    low = name.lower()
    if not low.endswith(PKG_EXT):
        return False
    return not any(p in low for p in SKIP_ASSET_PART)


def line_of(rel):
    """把一次发布归到某个平台线上：Android / iOS / 通用。

    同一个仓库常常安卓、iOS 各发一条 release，只取每个平台最新那条做卡片。
    """
    s = ((rel.get('tag') or '') + ' ' + (rel.get('name') or '')).lower()
    if 'android' in s or 'apk' in s:
        return 'Android'
    if 'ios' in s or 'ipa' in s:
        return 'iOS'
    return '通用'


def token():
    try:
        out = subprocess.run(
            ['git', 'credential', 'fill'],
            input='protocol=https\nhost=github.com\n\n',
            capture_output=True, text=True, timeout=20).stdout
        for line in out.splitlines():
            if line.startswith('password='):
                return line[len('password='):].strip()
    except Exception:
        pass
    return os.environ.get('GITHUB_TOKEN', '')


def api(url, tok):
    req = urllib.request.Request(url)
    req.add_header('Accept', 'application/vnd.github+json')
    if tok:
        req.add_header('Authorization', 'Bearer ' + tok)
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.loads(r.read().decode('utf-8'))


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def scan_mirror():
    """gh/ 目录里的文件 → {文件名: {path, size, sha256}}"""
    out = {}
    if not os.path.isdir(MIRROR_DIR):
        return out
    for name in sorted(os.listdir(MIRROR_DIR)):
        p = os.path.join(MIRROR_DIR, name)
        if not os.path.isfile(p) or name.startswith('.'):
            continue
        out[name] = {
            'path': 'gh/' + name,
            'size': os.path.getsize(p),
            'sha256': sha256_of(p),
        }
    return out


def kind_of(name):
    low = name.lower()
    for ext, label in EXT_KIND:
        if low.endswith(ext):
            return label
    return '文件'


def main():
    tok = token()
    mirror = scan_mirror()
    repos_raw = api('https://api.github.com/user/repos?per_page=100'
                    '&affiliation=owner&visibility=all', tok)

    items = []
    for r in repos_raw:
        name = r['name']
        if name in EXCLUDED:
            continue
        rels_raw = api('https://api.github.com/repos/%s/%s/releases?per_page=20'
                       % (USER, name), tok)

        # fork 没自己发版 → 直接用原作者仓库的 Release（安装包挂在原作者那边）
        upstream = ''
        if not any(rel.get('assets') for rel in rels_raw):
            src = r.get('source') or r.get('parent') or {}
            up = src.get('full_name') or ''
            if not up and r.get('fork'):
                # 列表接口不返回 source/parent，fork 要单独查一次详情
                try:
                    det = api('https://api.github.com/repos/%s/%s' % (USER, name), tok)
                    src = det.get('source') or det.get('parent') or {}
                    up = src.get('full_name') or ''
                except Exception:
                    up = ''
            if up and up != '%s/%s' % (USER, name):
                try:
                    up_rels = api('https://api.github.com/repos/%s/releases?per_page=20'
                                  % up, tok)
                except Exception:
                    up_rels = []
                if any(rel.get('assets') for rel in up_rels):
                    rels_raw = up_rels
                    upstream = up

        releases = []
        for rel in rels_raw:
            assets = []
            for a in rel.get('assets', []):
                if not is_pkg(a['name']):
                    continue
                m = mirror.get(a['name'])
                assets.append({
                    'file': a['name'],
                    'size': a['size'],
                    'kind': kind_of(a['name']),
                    'url': a['browser_download_url'],
                    'mirror': m['path'] if m else '',
                    'mirrorSize': m['size'] if m else 0,
                    'sha256': m['sha256'] if m else '',
                    'hits': a.get('download_count', 0),
                })
            if not assets:            # 只有 tag、没有附件的发布不算软件
                continue
            releases.append({
                'tag': rel['tag_name'],
                'name': rel['name'] or rel['tag_name'],
                'date': (rel.get('published_at') or '')[:10],
                'body': (rel.get('body') or '').strip().split('\n')[0][:90],
                'url': rel['html_url'],
                'pre': bool(rel.get('prerelease')),
                'assets': assets,
            })

        # 只有源码、没发布任何安装包的仓库不上站
        if not releases:
            continue

        releases.sort(key=lambda x: x['date'], reverse=True)

        # 每个平台线只保留最新一次发布（安卓 / iOS 各一条）；
        # 先挑正式版，正式版没有该平台时才退到预发布（滚动 preview 之类）
        featured = []
        seen_lines = set()
        for want_pre in (False, True):
            for rel in releases:
                if rel['pre'] != want_pre:
                    continue
                ln = line_of(rel)
                if ln in seen_lines:
                    continue
                seen_lines.add(ln)
                featured.append({
                    'line': ln,
                    'tag': rel['tag'],
                    'date': rel['date'],
                    'url': rel['url'],
                    'assets': rel['assets'],
                })

        files = sum(len(x['assets']) for x in featured)
        mirrored = sum(1 for x in featured for a in x['assets'] if a['mirror'])
        items.append({
            'id': name,
            'title': TITLES.get(name, name),
            'repo': '%s/%s' % (USER, name),
            'upstream': upstream,
            'desc': r.get('description') or '',
            'note': NOTES.get(name, ''),
            'lang': r.get('language') or '',
            'platforms': PLATFORMS.get(name, []),
            'updated': (r.get('pushed_at') or '')[:10],
            'stars': r.get('stargazers_count', 0),
            'url': r['html_url'],
            'files': files,
            'mirrored': mirrored,
            'featured': featured,
            'releases': releases,
        })

    # 有站内镜像的排前面，其余按更新时间倒序（稳定排序）
    items.sort(key=lambda x: x['updated'], reverse=True)
    items.sort(key=lambda x: 0 if x['mirrored'] else 1)

    data = {
        'user': USER,
        'updatedAt': time.strftime('%Y-%m-%d %H:%M'),
        'excluded': EXCLUDED,
        'stats': {
            'repos': len(items),
            'files': sum(x['files'] for x in items),
            'mirrored': sum(x['mirrored'] for x in items),
        },
        'repos': items,
    }

    if '--check' in sys.argv:
        print(json.dumps(data['stats'], ensure_ascii=False))
        for x in items:
            print('  %-18s files=%d mirrored=%d  %s' % (x['id'], x['files'], x['mirrored'], x['title']))
        return

    os.makedirs(os.path.join(ROOT, 'data'), exist_ok=True)
    payload = json.dumps(data, ensure_ascii=False, indent=2)
    with io.open(os.path.join(ROOT, 'data', 'gh.json'), 'w', encoding='utf-8', newline='') as f:
        f.write(payload + '\n')
    with io.open(os.path.join(ROOT, 'gh.js'), 'w', encoding='utf-8', newline='') as f:
        f.write('/* 由 scripts/sync_gh.py 自动生成，请勿手工编辑 */\n')
        f.write('window.GHDATA = ' + payload + ';\n')

    print('repos=%d files=%d mirrored=%d → gh.js 已更新（%s）'
          % (data['stats']['repos'], data['stats']['files'],
             data['stats']['mirrored'], data['updatedAt']))


if __name__ == '__main__':
    main()
