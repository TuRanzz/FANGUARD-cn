# -*- coding: utf-8 -*-
"""FANGUARD 官方新卡 / 页面更新检测（只读，不改任何游戏文件）。

用法：
    python 新卡检测.py                 每 5 分钟检查一次（Ctrl+C 退出）
    python 新卡检测.py --once          只检查一次
    python 新卡检测.py --interval 180  改检查间隔（秒）

流程：先读官方 version.json（小文件）→ 构建号没变就报「无新卡更新」；
      构建号变了才下载官方整页 → 解析卡库 → 和上次记录的卡池对比：
      多出来的卡 = 新卡；构建号变了但卡池没变 = 官方页面更新、无新卡。
记录文件：<工具目录>\tools\新卡检测_状态.json
"""
import argparse
import gzip
import hashlib
import json
import os
import sys
import time
import urllib.request

try:
    for _n in ('stdout', 'stderr'):
        _s = getattr(sys, _n)
        if hasattr(_s, 'reconfigure'):
            _s.reconfigure(errors='replace')
except Exception:
    pass

TOOLS = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'tools')  # <工具>\tools
UPDATER = os.path.join(TOOLS, 'updater')                   # 随包官方原始页缓存
STATE = os.path.join(TOOLS, '新卡检测_状态.json')
ORIGIN = 'https://fanguard-d.pages.dev'
MIRROR_BASE = os.environ.get('FG_MIRROR')
if MIRROR_BASE is None:
    MIRROR_BASE = ','.join([
        'http://36.212.5.197:8888/page/',
        'http://36.212.5.197:9000/page/',
    ])
MIRROR_SITES = [x.strip() for x in (MIRROR_BASE or '').split(',') if x.strip()]


def fetch(url, timeout=60, tries=2):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)',
                'Accept-Encoding': 'gzip',
            })
            with urllib.request.urlopen(req, timeout=timeout) as r:
                data = r.read()
                if (r.headers.get('Content-Encoding') or '').lower() == 'gzip':
                    data = gzip.decompress(data)
                return data
        except Exception as e:
            last = e
            if i + 1 < tries:
                time.sleep(2)
    raise last


def page_build_id(text):
    import re
    m = (re.search(r'vanguard-browser-([0-9a-f]{16})', text)
         or re.search(r'__build\s*=\s*\{\s*fingerprint\s*:\s*"([0-9a-f]{16})', text))
    return m.group(1) if m else None


def page_version(text):
    import re
    m = re.search(r'version:"([0-9][^"]*)"', text)
    if m:
        return m.group(1)
    m = re.search(r'vanguard-browser-([0-9]+(?:\.[0-9]+)+)-([0-9a-f]{16})', text)
    return m.group(1) if m else '?'


def parse_cards(text):
    """从官方整页里解析卡库（与 update.py read_cards 同一套锚点）。"""
    marker = 'const raw=[{"id":'
    if marker in text:
        i = text.index('const raw=') + len('const raw=')
    else:
        i = text.index('cards:[{"id":"')
        i = text.index('[', i)
    cards, _ = json.JSONDecoder().raw_decode(text, i)
    return cards


def card_name(c):
    n = c.get('name') or {}
    return n.get('ja') or n.get('en') or n.get('ko') or ''


def load_local_ids():
    """本机随包缓存的官方原始页 → 卡池（用来做第一次基线）。"""
    for p in (os.path.join(UPDATER, 'index.raw.html'),
              os.path.join(UPDATER, 'index.raw.html.gz')):
        if not os.path.exists(p):
            continue
        try:
            if p.endswith('.gz'):
                with gzip.open(p, 'rb') as f:
                    text = f.read().decode('utf-8', 'replace')
            else:
                with open(p, encoding='utf-8', errors='replace') as f:
                    text = f.read()
            cards = parse_cards(text)
            return [c.get('id') for c in cards if c.get('id')], page_build_id(text), page_version(text)
        except Exception as e:
            print('  ! 读取本机官方原始页缓存失败：%s' % e)
    return [], None, '?'


def fetch_official_page(want_build):
    """先试国内镜像（校验构建号 + sha256），再回退官方站。"""
    if want_build and MIRROR_SITES:
        stamp = '?t=%d' % int(time.time())
        for base in MIRROR_SITES:
            try:
                meta = json.loads(fetch(base + 'meta.json' + stamp, timeout=6, tries=1).decode('utf-8'))
            except Exception:
                continue
            if (meta.get('build') or '') != want_build:
                continue
            try:
                raw = fetch(base + 'index.html.gz' + stamp, timeout=180, tries=2)
                want_sha = (meta.get('gzSha256') or '').lower()
                if want_sha and hashlib.sha256(raw).hexdigest() != want_sha:
                    continue
                data = gzip.decompress(raw)
                want_len = int(meta.get('rawBytes') or 0)
                if want_len and len(data) != want_len:
                    continue
                return data
            except Exception:
                continue
    return fetch(ORIGIN + '/', timeout=180, tries=3)


def load_state():
    try:
        with open(STATE, encoding='utf-8') as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def save_state(ids, build, version, names):
    d = {
        'updatedAt': time.strftime('%Y-%m-%d %H:%M:%S'),
        'version': version,
        'build': build,
        'count': len(ids),
        'ids': ids,
        'names': names,
    }
    tmp = STATE + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(d, f, ensure_ascii=False)
    os.replace(tmp, STATE)


def stamp():
    return time.strftime('%H:%M:%S')


def check_once(state):
    """返回 (code, state)。code: 0=无新卡/无更新, 1=有新卡, 2=网络失败。"""
    try:
        meta = json.loads(fetch(ORIGIN + '/version.json', timeout=12, tries=2).decode('utf-8'))
        ver = meta.get('version', '?')
        build = (meta.get('fingerprint') or '')[:16] or None
    except Exception as e:
        print('[%s] 连接官方失败：%s（下次再试）' % (stamp(), str(e)[:80]))
        return 2, state

    old_ids = [i for i in (state.get('ids') or []) if i]
    old_build = state.get('build')
    names = state.get('names') or {}
    if not old_ids:
        local_ids, local_build, local_ver = load_local_ids()
        if local_ids:
            old_ids, old_build, names = local_ids, local_build, {}
            save_state(old_ids, old_build, local_ver if local_ver != '?' else ver, {})
            print('  首次运行：用本机随包页面做基线（%s / %s，%d 张卡）'
                  % (local_ver, local_build or '?', len(local_ids)))
        else:
            print('  首次运行：本机没有可用的官方页面缓存，改用官网当前页面做基线')
            text = fetch_official_page(build).decode('utf-8', 'replace')
            cards = parse_cards(text)
            ids = [c.get('id') for c in cards if c.get('id')]
            ver = page_version(text) if ver == '?' else ver
            build = build or page_build_id(text)
            save_state(ids, build, ver, {})
            print('[%s] 无新卡更新（基线已建立：官方 %s，卡池 %d 张）' % (stamp(), ver, len(ids)))
            return 0, load_state()

    if build and old_build and build == old_build:
        print('[%s] 无新卡更新（官方 %s，构建 %s，卡池 %d 张）'
              % (stamp(), ver, build, len(old_ids)))
        return 0, state

    # 构建号变了（或状态里没有构建号）→ 下载整页看卡池
    try:
        text = fetch_official_page(build).decode('utf-8', 'replace')
        cards = parse_cards(text)
    except Exception as e:
        print('[%s] 官方有更新（%s / %s），但下载页面失败：%s' % (stamp(), ver, build or '?', str(e)[:80]))
        return 2, state

    cur_ids = [c.get('id') for c in cards if c.get('id')]
    old_set = set(old_ids)
    new_cards = [c for c in cards if c.get('id') and c.get('id') not in old_set]
    removed = [i for i in old_ids if i not in set(cur_ids)]
    new_names = dict(names)
    for c in new_cards:
        new_names[c['id']] = card_name(c)
    save_state(cur_ids, build or page_build_id(text), ver, new_names)

    if new_cards:
        print('=' * 56)
        print('[%s] ★ 有新卡更新！官方 %s（构建 %s）：新增 %d 张（卡池 %d → %d）'
              % (stamp(), ver, build or '?', len(new_cards), len(old_ids), len(cur_ids)))
        for c in new_cards:
            print('   + %s  %s' % (c.get('id'), card_name(c)))
        if removed:
            print('   （官方移除 %d 张：%s）' % (len(removed), '、'.join(removed[:20])))
        print('   如需实装汉化：把这段发给作者，或自行在 zh_names.json / zh_text.json 补条目后重打。')
        print('=' * 56)
        return 1, load_state()

    print('[%s] 官方页面有更新，但无新卡（%s → %s / 构建 %s，卡池仍是 %d 张）'
          % (stamp(), state.get('version', '?'), ver, build or '?', len(cur_ids)))
    return 0, load_state()


def main():
    ap = argparse.ArgumentParser(description='FANGUARD 新卡 / 页面更新检测')
    ap.add_argument('--once', action='store_true', help='只检查一次')
    ap.add_argument('--interval', type=int, default=300, help='检查间隔秒数（默认 300 = 5 分钟）')
    args = ap.parse_args()
    interval = max(30, int(args.interval))

    print('=' * 56)
    print('  FANGUARD 新卡检测  ·  每 %d 秒检查一次  ·  Ctrl+C 退出' % interval)
    print('  官网：%s   状态文件：%s' % (ORIGIN, STATE))
    print('=' * 56)

    state = load_state()
    while True:
        code, state = check_once(state)
        if args.once:
            return code
        try:
            time.sleep(interval)
        except KeyboardInterrupt:
            print('\n已退出。')
            return 0


if __name__ == '__main__':
    try:
        rc = main()
    except KeyboardInterrupt:
        print('\n已退出。')
        rc = 0
    sys.exit(rc)
