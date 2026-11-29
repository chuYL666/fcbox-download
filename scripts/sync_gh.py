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
    'mijia-win': '米家桌面版',
    '-TV': '番茄 TV',
    'AVBox': 'AVBox（TVBox 改版）',
    'hongguo-player': '红果短剧电脑版',
    'iDuanJu': 'i短剧',
    'fcbox-download': '丰巢软件下载站',
    'fujun309.github.io': '个人主页',
    'Mihome-PC': 'MijiaDesk 定制版',
    'OES-NPU': 'OES 飞牛 NPU 固件',
}

PLATFORMS = {
    'mijia-win': ['Windows'],
    '-TV': ['Android TV'],
    'AVBox': ['Android TV'],
    'hongguo-player': ['Windows', 'macOS'],
    'iDuanJu': ['iOS'],
    'fcbox-download': ['Web'],
    'fujun309.github.io': ['Web'],
    'Mihome-PC': ['Windows'],
    'OES-NPU': ['飞牛 OS'],
}

# 仓库级备注（卡片副标题下方的一行灰字）
NOTES = {
    '-TV': '只提供源码与技术记录，作者未发布安装包',
    'AVBox': '源码仓库，未发布安装包',
    'hongguo-player': '源码仓库，安装包走作者自己的分发渠道',
    'iDuanJu': 'iOS 工程，未发布 IPA',
    'fcbox-download': '就是本站的源码仓库',
    'fujun309.github.io': 'GitHub Pages 静态站，不是软件',
}

EXT_KIND = [
    ('.zip', '压缩包'), ('.7z', '压缩包'), ('.rar', '压缩包'),
    ('.exe', '安装程序'), ('.msi', '安装程序'), ('.dmg', '磁盘映像'),
    ('.apk', '安卓安装包'), ('.ipa', 'iOS 安装包'),
    ('.fpk', '飞牛应用包'), ('.pkg', '安装包'), ('.sha256', '校验文件'),
]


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
        releases = []
        for rel in rels_raw:
            assets = []
            for a in rel.get('assets', []):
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
                'assets': assets,
            })

        # 只有源码、没发布任何安装包的仓库不上站
        if not releases:
            continue

        files = sum(len(x['assets']) for x in releases)
        mirrored = sum(1 for x in releases for a in x['assets'] if a['mirror'])
        items.append({
            'id': name,
            'title': TITLES.get(name, name),
            'repo': '%s/%s' % (USER, name),
            'desc': r.get('description') or '',
            'note': NOTES.get(name, ''),
            'lang': r.get('language') or '',
            'platforms': PLATFORMS.get(name, []),
            'updated': (r.get('pushed_at') or '')[:10],
            'stars': r.get('stargazers_count', 0),
            'url': r['html_url'],
            'files': files,
            'mirrored': mirrored,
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
