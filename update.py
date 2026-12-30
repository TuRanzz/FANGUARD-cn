# -*- coding: utf-8 -*-
"""一键同步官方更新。
用法：
    python update.py            只检查 + 重建网页版（dist）
    python update.py --apk      同时重打包安卓 APK
    python update.py --force    即使版本没变也重建

流程：下载最新 index.html → 比对版本 → 备份旧页 → 跑 build_zh.py（打中文补丁）
      → 列出新卡缺口（缺中文名/卡文）→ 复制到 pack/ → 重打 zip →（可选）重打 APK
"""
import argparse
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import time
import urllib.request
import zipfile

# 控制台是 cp936 时，遇到无法编码的字符也不要崩
class _SafeStream:
    """包一层 stdout/stderr：编码不了的字符就地替换，绝不让 print 抛异常。"""

    def __init__(self, raw):
        self._raw = raw

    def write(self, text):
        try:
            return self._raw.write(text)
        except UnicodeEncodeError:
            enc = getattr(self._raw, 'encoding', None) or 'utf-8'
            return self._raw.write(text.encode(enc, 'replace').decode(enc, 'replace'))
        except Exception:
            return 0

    def __getattr__(self, item):
        return getattr(self._raw, item)


for _name in ('stdout', 'stderr'):
    try:
        _raw = getattr(sys, _name)
        if hasattr(_raw, 'reconfigure'):
            _raw.reconfigure(errors='replace')
        setattr(sys, _name, _SafeStream(_raw))
    except Exception:
        pass

ROOT = os.path.dirname(os.path.abspath(__file__))
# 分发出去的包里，本文件位于 <游戏目录>\tools\updater\ ，游戏根目录要在上面两层；
# 开发目录里本文件就在根目录，两者行为保持一致。
_UP = os.path.dirname(ROOT)
PAGE_ONLY = os.path.basename(_UP) == 'tools'
GAME_ROOT = os.path.dirname(_UP) if PAGE_ONLY else ROOT
ORIGIN = 'https://fanguard-d.pages.dev'
# 第二个页面源：自建 nginx 上的 index.html.gz（约 4 MB，国内直连）。
# 官方页在 Cloudflare，校园网能慢到 2 KB/s；先试镜像，构建号对不上就回退官方站。
MIRROR_BASE = os.environ.get('FG_MIRROR')
if MIRROR_BASE is None:
    MIRROR_BASE = ','.join([
        'http://36.212.5.197:8888/page/',
        'http://36.212.5.197:9000/page/',
    ])
MIRROR_SITES = [x.strip() for x in (MIRROR_BASE or str()).split(',') if x.strip()]
SRC = os.path.join(ROOT, 'index.html')           # 上游页面（补丁输入）
RAW_CACHE = os.path.join(ROOT, 'index.raw.html')  # 官方原始页缓存（只更新词典时不必重新下载）
RAW_CACHE_GZ = RAW_CACHE + '.gz'  # 随包分发的压缩版缓存
DIST = os.path.join(ROOT, 'dist', 'index.html')  # 打好补丁的页面
GAME_PAGE = os.path.join(GAME_ROOT, 'index.html')  # 用户实际打开的那个文件
PACK = os.path.join(GAME_ROOT, 'pack')
# 分发包根目录只放「启动汉化版.cmd」；页面与所有脚本都在 工具\ 里，脚本自己按所在目录找文件
PACK_APP = os.path.join(PACK, '工具')
PACK_DOC = os.path.join(PACK, '使用说明')
ZIP = os.path.join(GAME_ROOT, 'FANGUARD汉化版.zip')
WORK = ROOT if PAGE_ONLY else ROOT


def sha(path):
    if not os.path.exists(path):
        return None
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def _curl(url, timeout=300):
    """curl 优先：国内到 Cloudflare 大约 5Mbps，curl 比 urllib 少绕弯，也更容易续传。"""
    exe = shutil.which('curl') or shutil.which('curl.exe')
    if not exe:
        return None
    try:
        p = subprocess.run(
            [exe, '-sS', '--compressed', '--max-time', str(timeout), '-A',
             'Mozilla/5.0 (Windows NT 10.0; Win64; x64)', url],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if p.returncode == 0 and p.stdout:
            return p.stdout
        if p.stderr:
            print(f'  curl 失败（{p.stderr.decode("utf-8", "replace").strip()[:120]}），改用 urllib')
    except Exception as e:
        print(f'  curl 调用失败（{e}），改用 urllib')
    return None


def fetch(url, timeout=180, tries=3):
    got = _curl(url, timeout)
    if got:
        return got
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)', 'Accept-Encoding': 'gzip'})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                data = r.read()
                if (r.headers.get('Content-Encoding') or '').lower() == 'gzip':
                    import gzip
                    data = gzip.decompress(data)
                return data
        except Exception as e:  # TLS 握手偶发超时，重试一次通常就好
            last = e
            if i + 1 < tries:
                print(f'  重试 {i + 2}/{tries}（{e}）')
                time.sleep(3)
    raise last


def fetch_page_mirror(want_build):
    # 从自建镜像取官方页（gz，约 4 MB）。构建号与官方一致才用。
    # 成功返回 bytes（解压后的 HTML），任何不对都返回 None，让调用方回退官方站。
    if not want_build or not MIRROR_SITES:
        return None
    stamp = '?t=%d' % int(time.time())
    for base in MIRROR_SITES:
        got = _mirror_try(base, want_build, stamp)
        if got is not None:
            return got
    return None


def _mirror_try(base, want_build, stamp):
    try:
        meta = json.loads(fetch(base + 'meta.json' + stamp, timeout=5, tries=1).decode('utf-8'))
    except Exception as e:
        print(f'  镜像暂不可用（{str(e)[:80]}），走官方站')
        return None
    if (meta.get('build') or '') != want_build:
        print(f"  镜像还是 {meta.get('build') or '?'}，官方已到 {want_build}，走官方站")
        return None
    try:
        import gzip
        t0 = time.time()
        raw = fetch(base + 'index.html.gz' + stamp, timeout=300, tries=2)
        want_sha = (meta.get('gzSha256') or '').lower()
        if want_sha and hashlib.sha256(raw).hexdigest() != want_sha:
            print('  ! 镜像校验失败，走官方站')
            return None
        data = gzip.decompress(raw)
        want_len = int(meta.get('rawBytes') or 0)
        if want_len and len(data) != want_len:
            print('  ! 镜像长度不符，走官方站')
            return None
        print('  镜像下载成功：%.1f MB / %.1f 秒' % (len(data) / 1048576.0, time.time() - t0))
        return data
    except Exception as e:
        print(f'  镜像下载失败（{str(e)[:80]}），走官方站')
        return None

CDN_BASE = 'https://fanguard-cn-1317896332.cos.ap-guangzhou.myqcloud.com/cn/'
DICT_FILES = ('zh_names.json', 'zh_text.json', 'zh_ui.json', 'zh_extra.json',
              'zh_ko_fallback.json', 'zh_labels.json')

def cdn_meta():
    """CDN 上的汉化包清单；拿不到就返回 None（后面走原来的整页下载）"""
    try:
        raw = fetch(CDN_BASE + 'latest.json?t=%d' % int(time.time()), timeout=15, tries=2)
        meta = json.loads(raw.decode('utf-8'))
        if meta.get('schema') == 1 and (meta.get('package') or {}).get('sha256'):
            return meta
    except Exception as e:
        print(f'  CDN 清单不可用（{e}）')
    return None

def pack_files_stale(meta):
    """patchVer 没变、但包内脚本与本机不一致 -> 也要重下一次包。

    汉化包里的 build_zh.py 才是注入逻辑本体（界面标签、已知触发计数器都在里面），
    老机器的 update.py 只认词典和两个更新器文件，所以必须靠「新 update.py 会连带
    替换 build_zh.py」这条链自愈；把 update.py 自己也纳入比对，才不会永远停在旧脚本上。
    """
    files = (meta or {}).get('files') or {}
    checks = [('build_zh.py', os.path.join(ROOT, 'build_zh.py')),
              ('selfupdate/update.py', os.path.abspath(__file__))]
    if PAGE_ONLY:
        checks.append(('selfupdate/serve.ps1', os.path.join(GAME_ROOT, 'serve.ps1')))
        checks.append(('selfupdate/boot.ps1', os.path.join(GAME_ROOT, 'boot.ps1')))
    for member, path in checks:
        want = ((files.get(member) or {}).get('sha256') or '').lower()
        if not want:
            continue
        try:
            if not os.path.exists(path):
                return True
            if hashlib.sha256(open(path, 'rb').read()).hexdigest() != want:
                return True
        except Exception:
            return True
    return False


def apply_cdn_pack(meta):
    """只下汉化包（约 600KB），校验 sha256 后写入词典；页面不动。
    成功返回 True。"""
    pkg = meta.get('package') or {}
    name = pkg.get('file') or ''
    if not name.endswith('.zip'):
        return False
    tmp = os.path.join(ROOT, '_dev', '_cdn_pack.zip')
    os.makedirs(os.path.dirname(tmp), exist_ok=True)
    raw = fetch(CDN_BASE + name + '?t=%d' % int(time.time()), timeout=120, tries=3)
    want = (pkg.get('sha256') or '').lower()
    got = hashlib.sha256(raw).hexdigest()
    if want and got != want:
        print(f'  ! 汉化包校验失败（{got[:12]} != {want[:12]}）')
        return False
    with open(tmp, 'wb') as f:
        f.write(raw)
    updated = []
    boot_changed = False
    _meta_files = meta.get('files') or {}
    with zipfile.ZipFile(tmp) as z:
        names = z.namelist()
        for path in names:
            base = os.path.basename(path)
            if base in DICT_FILES:
                with open(os.path.join(ROOT, base), 'wb') as f:
                    f.write(z.read(path))
                updated.append(base)
        # 更新器自身也随包升级：像「只比条目数、不比 patchVer」这种逻辑 bug，
        # 老机器不换整包就永远卡住，所以包里带着新 update.py / serve.ps1 就地替换。
        # build_zh.py 才是注入逻辑本体（中文文本、界面标签、已知触发计数器都在里面）：
        # 它不随包升级的话，老机器换十次词典也不会多出新功能。
        self_up = [('selfupdate/update.py', os.path.abspath(__file__)),
                   ('build_zh.py', os.path.join(ROOT, 'build_zh.py'))]
        if PAGE_ONLY:
            self_up.append(('selfupdate/serve.ps1', os.path.join(GAME_ROOT, 'serve.ps1')))
            # 启动器本体也随包升级（只在分发包里）：覆盖后由 serve.ps1 提示「立即重启生效」
            self_up.append(('selfupdate/boot.ps1', os.path.join(GAME_ROOT, 'boot.ps1')))
        # 锚点规则表（p64-anchors）：几百字节，随包一起换。它决定了「官方改页面时能不能自动过」，
        # 不换的话老机器还是会因为某条锚点从 1 处变 2 处直接 PATCH FAILED。
        if 'patch-rules.json' in names:
            self_up.append(('patch-rules.json', os.path.join(ROOT, 'patch-rules.json')))
            _upd = os.path.join(ROOT, 'tools', 'updater')
            if os.path.isdir(_upd):
                self_up.append(('patch-rules.json', os.path.join(_upd, 'patch-rules.json')))
        for member, dst in self_up:
            if member not in names:
                continue
            data = z.read(member)
            _exp = (((_meta_files.get(member) or {}).get('sha256')) or '').lower()
            if _exp and hashlib.sha256(data).hexdigest() != _exp:
                print(f'  ! 包内 {member} 的 sha256 与清单不符，跳过替换')
                continue
            if os.path.exists(dst) and open(dst, 'rb').read() == data:
                continue
            try:
                shutil.copy2(dst, dst + '.bak')
            except Exception:
                pass
            with open(dst, 'wb') as f:
                f.write(data)
            updated.append(os.path.basename(dst) + '(更新器)')
            print(f'  更新器已升级: {os.path.basename(dst)}')
            if PAGE_ONLY and member == 'selfupdate/boot.ps1':
                boot_changed = True
    os.remove(tmp)
    if boot_changed:
        # 给 serve.ps1 留标记：它会在更新流程结束时提示「现在重启生效」
        try:
            with open(os.path.join(GAME_ROOT, '.boot_updated'), 'w', encoding='utf-8') as f:
                f.write(time.strftime('%Y-%m-%d %H:%M:%S'))
            print('  启动器本体已更新 (boot.ps1)，重启后生效')
        except Exception as e:
            print(f'  ! 写重启标记失败（{e}）')
    print(f'  汉化包 {name}（{len(raw):,} bytes, sha256 校验通过），更新词典 {len(updated)} 个')
    return bool(updated)


STATE_FILE = os.path.join(ROOT, '.cdn_state.json')

def load_state():
    try:
        return json.loads(open(STATE_FILE, encoding='utf-8').read())
    except Exception:
        return {}

def save_state(meta, source='cdn-pack'):
    """记下这次用的是哪一版汉化包，启动器靠它判断要不要再问 CDN"""
    try:
        data = {
            'patchVer': meta.get('patchVer'),
            'gameVersion': meta.get('gameVersion'),
            'gameBuild': meta.get('gameBuild'),
            'dictionary': meta.get('dictionary') or {},
            'source': source,
            'appliedAt': time.strftime('%Y-%m-%dT%H:%M:%S'),
        }
        with open(STATE_FILE, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
    except Exception as e:
        print(f'  ! 写入状态文件失败（{e}）')

def page_version(text):
    m = re.search(r'version:"([0-9][^"]*)"', text)
    return m.group(1) if m else '?'


def _page_bid(path):
    try:
        with open(path, encoding='utf-8', errors='replace') as f:
            return page_build_id(f.read()) or ''
    except Exception:
        return ''


def heal_game_page():
    r"""启动器真正打开的是 GAME_PAGE（工具\index.html），而 dist 才是最新产物。
    用户手动回退旧页、或上次写入半途失败时，这里把它对齐回来；返回是否改动。
    不能只比构建号：官方构建号没变、只是词典/补丁变了的时候，两边构建号相同但内容不同。"""
    if os.path.abspath(DIST) == os.path.abspath(GAME_PAGE):
        return False
    if not (os.path.exists(DIST) and os.path.exists(GAME_PAGE)):
        return False
    if sha(DIST) == sha(GAME_PAGE):
        return False
    try:
        shutil.copy2(GAME_PAGE, GAME_PAGE + '.bak')
    except Exception:
        pass
    shutil.copy2(DIST, GAME_PAGE)
    print(f'  页面已对齐最新产物（{os.path.relpath(GAME_PAGE, GAME_ROOT)}，旧页留作 index.html.bak）')
    return True


def page_build_id(text):
    """官方页面内嵌的构建号（version.json 里 fingerprint 的前 16 位）。
    官方自己就是靠它判断「同版本号但内容变了」，只比版本号会漏更新。"""
    m = (re.search(r'vanguard-browser-([0-9a-f]{16})', text)
         or re.search(r'__build\s*=\s*\{\s*fingerprint\s*:\s*"([0-9a-f]{16})', text))
    return m.group(1) if m else None


def read_cards(path):
    with open(path, encoding='utf-8') as f:
        s = f.read()
    marker = 'const raw=[{"id":'
    if marker in s:
        i = s.index('const raw=') + len('const raw=')
    else:
        # 1.0.96 起官方整页改成单 module，卡库内联为 cards:[{"id":"...
        i = s.index('cards:[{"id":"')
        i = s.index('[', i)
    cards, _ = json.JSONDecoder().raw_decode(s, i)
    return cards


def load_json(name):
    p = os.path.join(ROOT, name)
    if not os.path.exists(p):
        return {}
    with open(p, encoding='utf-8') as f:
        return json.load(f)


def gaps(cards, zh_names, zh_text):
    miss_name, miss_text = [], []
    for c in cards:
        cid = c.get('id')
        if not cid:
            continue
        if cid not in zh_names:
            miss_name.append(cid)
        if cid not in zh_text and (c.get('text') or {}).get('ja'):
            miss_text.append(cid)
    return miss_name, miss_text


def _decode(raw):
    """子进程输出解码：先按 UTF-8，再退按 cp936，最后兜底替换。"""
    if not raw:
        return ''
    for enc in ('utf-8', 'cp936'):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode('utf-8', 'replace')


def run(cmd, cwd=ROOT):
    print('  $', ' '.join(cmd))
    env = dict(os.environ)
    env['PYTHONIOENCODING'] = 'utf-8'          # 子进程统一吐 UTF-8，避免 cp936/UTF-8 混读出替换符
    env['PYTHONUTF8'] = '1'
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, env=env)
    out = _decode(p.stdout).strip()
    if out:
        print('\n'.join('    ' + line for line in out.splitlines()))
    if p.returncode != 0:
        err = _decode(p.stderr).strip()
        if err:
            print('    [stderr] ' + err.replace('\n', '\n    '))
        raise SystemExit(f'命令失败（exit {p.returncode}）：{" ".join(cmd)}')
    return out


def archive_old(out_dir, ext, keep=None):
    """把 发布\\ 里旧版本的成品挪到 发布\\历史版本\\，只留最新的在根目录。

    只归档带版本号的成品（如 FANGUARD汉化版_1.0.79-p37-remote[..].zip），工具包不动。
    keep 传刚生成的文件名，避免把它自己归档掉。
    """
    import glob
    def _vered(name):
        if name.startswith('离线'):
            return False
        return bool(re.search(r'[_\[]1\.0\.\d+', name))
    if keep:
        keep = os.path.basename(keep)
    names = sorted(
        [p for p in glob.glob(os.path.join(out_dir, '*' + ext))
         if _vered(os.path.basename(p)) and os.path.basename(p) != keep],
        key=os.path.getmtime)
    if not names:
        return
    old = os.path.join(out_dir, '历史版本')
    os.makedirs(old, exist_ok=True)
    # keep 已在上面被排除；没传 keep 时保留 mtime 最新的一份
    for p in (names if keep else names[:-1]):
        dst = os.path.join(old, os.path.basename(p))
        if os.path.exists(dst):
            os.remove(dst)
        shutil.move(p, dst)
        print(f'  (旧版归档) {os.path.basename(p)} -> 历史版本')


def local_patch_tag():
    """本机当前补丁版本号（用于成品文件名）。"""
    try:
        src = open(os.path.join(ROOT, 'selfupdate', 'app', 'src', 'com', 'fanguard', 'cn', 'MainActivity.java'), encoding='utf-8').read()
        m = re.search(r'PATCH_VER\s*=\s*"([^"]+)"', src)
        if m:
            return m.group(1)
    except Exception:
        pass
    try:
        st = json.load(open(STATE_FILE, encoding='utf-8'))
        if st.get('patchVer'):
            return st['patchVer']
    except Exception:
        pass
    return 'p0'


def zip_name():
    """分发包名：底包版本 + 补丁版本都写进去，下载下来一眼能分清是哪一版。"""
    try:
        v = page_version(open(SRC, encoding='utf-8').read())
    except Exception:
        v = '1.0.unknown'
    return 'FANGUARD汉化版_%s-%s[实验性全文件自愈].zip' % (v, local_patch_tag())


def sync_updater(data_root=None):
    """把当前的 build_zh.py 和词典同步进 tools\\updater\\（或 kit 的 updater 目录）。

    这一步必须每次都做：检查更新.cmd 用的是包内那份 build_zh.py，如果它是旧副本，
    重新生成的页面就会缺补丁（比如建房后看不到房间面板）。
    """
    src = ROOT
    for target in (os.path.join(PACK_APP, 'tools', 'updater'),
                   os.path.join(ROOT, 'kit', '安卓更新工具', 'tools', 'updater')):
        if data_root is not None:
            target = os.path.join(data_root, 'tools', 'updater')
        if not os.path.isdir(os.path.dirname(target)):
            continue
        os.makedirs(target, exist_ok=True)
        for name in ('build_zh.py', 'update.py', 'import_decks.py',
                     'zh_ui.json', 'zh_extra.json', 'zh_names.json',
                     'zh_text.json', 'zh_labels.json', 'index.raw.html.gz'):
            s = os.path.join(src, name)
            if os.path.exists(s):
                shutil.copy2(s, os.path.join(target, name))
        # 分发包要带上当前汉化包状态：以前这一格从不同步，包里一直残留很久以前的
        # .cdn_state.json（p77-1097 / 1.0.97），看包像是「底包还是旧版汉化包」。
        try:
            st_txt = ''
            if os.path.exists(SRC):
                st_txt = open(SRC, encoding='utf-8', errors='replace').read()
            state = {
                'patchVer': local_patch_tag(),
                'gameVersion': page_version(st_txt) if st_txt else '?',
                'gameBuild': page_build_id(st_txt) or '',
                'dictionary': {'names': len(load_json('zh_names.json')),
                               'texts': len(load_json('zh_text.json'))},
                'source': 'bundled',
                'appliedAt': time.strftime('%Y-%m-%dT%H:%M:%S'),
            }
            with open(os.path.join(target, '.cdn_state.json'), 'w', encoding='utf-8') as f:
                json.dump(state, f, ensure_ascii=False, indent=1)
        except Exception as e:
            print(f'  ! 写入分发包状态文件失败（{e}）')
        # 别把编译缓存留在包里
        pyc = os.path.join(target, '__pycache__')
        if os.path.isdir(pyc):
            shutil.rmtree(pyc, ignore_errors=True)


def tidy_release():
    r"""让 发布\ 根目录只留最新成品：zip / 自更新版 APK / 最新公告图 / 最新使用说明图。

    其余（底版 APK、旧的分竖屏/横屏包、idsig、旧公告、原理图、工具包、说明.txt）按类别归到 发布\归档\ 里。
    """
    out = pathlib.Path(ROOT) / "发布"
    if not out.is_dir():
        return
    def move(p, group):
        d = out / "归档" / group
        d.mkdir(parents=True, exist_ok=True)
        dst = d / p.name
        i = 2
        while dst.exists():
            dst = d / ("%s (%d)%s" % (p.stem, i, p.suffix))
            i += 1
        shutil.move(str(p), str(dst))
        return dst

    files = [p for p in out.iterdir() if p.is_file()]

    # 公告图 / 使用说明图：只留最新的
    for prefix, group in (("更新公告_", "旧公告"), ("使用说明_", "旧说明")):
        cands = sorted([p for p in files if p.name.startswith(prefix) and p.suffix.lower() == ".png"],
                       key=lambda p: p.stat().st_mtime)
        for p in cands[:-1]:
            if p.exists():
                move(p, group)

    # 自更新版 APK：文件名带底包版本与补丁版本，只留最新一份
    apks = sorted([p for p in out.iterdir()
                   if p.is_file() and p.suffix.lower() == '.apk' and p.name.startswith('FANGUARD-cn-')],
                  key=lambda p: p.stat().st_mtime)
    for p in apks[:-1]:
        if p.exists():
            move(p, '底版APK')

    for p in [p for p in out.iterdir() if p.is_file()]:
        n = p.name
        if n.endswith(".idsig"):
            if p.exists():
                d = out / "归档" / "签名"
                d.mkdir(parents=True, exist_ok=True)
                dst = d / n
                if dst.exists():
                    dst.unlink()
                shutil.move(str(p), str(dst))
        elif n.startswith("[底版版本"):
            if p.exists():
                move(p, "底版APK")
        elif n.startswith("FANGUARD-cn-自更新版-") and n.endswith(".apk"):
            # 合并包上线后，分竖屏/横屏的旧自更新包只留作历史
            if p.exists():
                move(p, "底版APK")
        elif n.startswith("FANGUARD自更新版原理"):
            if p.exists():
                move(p, "工具与原理")
        elif n == "安卓自助更新工具.zip" or n == "说明.txt":
            if p.exists():
                move(p, "工具与原理")


def write_notes_txt():
    """把 pack_notes.json 里当前补丁版本的更新说明写进 工具\notes.txt（离线兜底那份）。"""
    import json as _json
    try:
        tag = local_patch_tag()
        with open(os.path.join(ROOT, 'pack_notes.json'), 'rb') as f:
            data = _json.loads(f.read().decode('utf-8-sig'))
        items = ((data.get(tag) or {}).get('items') or [])
        if not items:
            return
        body = '\ufeff' + ''.join('%d. %s\n' % (i + 1, s) for i, s in enumerate(items))
        target = os.path.join(PACK_APP, 'notes.txt')
        with open(target, 'wb') as f:
            f.write(body.replace('\n', '\r\n').encode('utf-8'))
        print('  更新说明: 工具\\notes.txt  %d 条（%s）' % (len(items), tag))
    except Exception as ex:
        print('  更新说明写入跳过:', ex)


def repack_zip():
    sync_updater()
    write_notes_txt()
    stage = os.path.join(ROOT, '_zipstage')
    dst = os.path.join(stage, 'FANGUARD汉化版')
    shutil.rmtree(stage, ignore_errors=True)
    os.makedirs(dst, exist_ok=True)
    # 根目录只留启动器
    for name in ('启动汉化版.cmd', '修复更新卡住.cmd'):
        src = os.path.join(PACK, name)
        if os.path.exists(src):
            shutil.copy2(src, os.path.join(dst, name))
    # 使用说明\：三份说明 + 更新日志放一起
    os.makedirs(os.path.join(dst, '使用说明'), exist_ok=True)
    for name in ('使用说明.txt', '使用说明.html', '使用说明.png', '更新日志.md'):
        src = os.path.join(PACK_DOC, name)
        if os.path.exists(src):
            shutil.copy2(src, os.path.join(dst, '使用说明', name))
    # 工具\：页面 + 全部脚本 + 制作原理 + 便携 Python
    app = os.path.join(dst, '工具')
    os.makedirs(app, exist_ok=True)
    for name in ('index.html', 'serve.ps1', 'boot.ps1', 'watch.ps1', 'import_decks.ps1',
                 '检查更新.cmd', '导入卡组.cmd', '制作原理.txt', 'repair_page.ps1',
                 'patch-rules.json'):
        src = os.path.join(PACK_APP, name)
        if os.path.exists(src):
            shutil.copy2(src, os.path.join(app, name))
    tools = os.path.join(PACK_APP, 'tools')
    if os.path.isdir(tools):
        shutil.copytree(tools, os.path.join(app, 'tools'))
    # 云端扩展脚本 + 更新说明兜底：首次离线也能用
    ext_dir = os.path.join(PACK_APP, 'ext')
    if os.path.isdir(ext_dir):
        shutil.copytree(ext_dir, os.path.join(app, 'ext'))
    notes_src = os.path.join(PACK_APP, 'notes.txt')
    if os.path.exists(notes_src):
        shutil.copy2(notes_src, os.path.join(app, 'notes.txt'))
    # 行尾/编码归一：.cmd 必须 CRLF（LF 会让 cmd.exe 拆错行），.ps1/.txt 要 UTF-8 BOM
    try:
        sys.path.insert(0, os.path.join(ROOT, '_dev'))
        from fix_line_endings import fix_tree  # type: ignore
        fixed = fix_tree(dst)
        if fixed:
            print('  行尾已修正: ' + ', '.join(fixed[:4]) + (' …' if len(fixed) > 4 else ''))
    except Exception as e:
        print(f'  ! 行尾归一失败（{e}），继续打包')
    # 打包时清掉 __pycache__，别把编译缓存塞给用户
    for dirpath, dirnames, _ in os.walk(dst):
        for d in list(dirnames):
            if d == '__pycache__':
                shutil.rmtree(os.path.join(dirpath, d), ignore_errors=True)
                dirnames.remove(d)
    out_dir = os.path.join(ROOT, '发布')
    os.makedirs(out_dir, exist_ok=True)
    target = os.path.join(out_dir, zip_name())
    if os.path.exists(target):
        os.remove(target)
    shutil.make_archive(target[:-4], 'zip', stage)
    shutil.rmtree(stage, ignore_errors=True)
    print(f'  zip: {os.path.basename(target)}  {os.path.getsize(target)/1048576:.2f} MB')
    archive_old(out_dir, '.zip', target)

    tidy_release()

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--apk', action='store_true', help='同时重打包安卓 APK')
    ap.add_argument('--force', action='store_true', help='版本没变也重建')
    ap.add_argument('--check', action='store_true', help='只报版本，不下载不重建')
    ap.add_argument('--no-cdn', action='store_true', help='不用 CDN 汉化包，强制走整页下载')
    args = ap.parse_args()

    print('[1/6] 检查官方版本 ...')
    try:
        meta = json.loads(fetch(ORIGIN + '/version.json', timeout=12, tries=2).decode('utf-8'))
        remote_version = meta.get('version', '?')
        remote_fp = (meta.get('fingerprint') or '')[:16] or None
    except Exception as e:
        print(f'  version.json 读取失败（{e}），改用页面内版本号')
        remote_version, remote_fp = '?', None

    local_from = GAME_PAGE if os.path.exists(GAME_PAGE) else SRC
    local_text = open(local_from, encoding='utf-8').read() if os.path.exists(local_from) else ''
    local_version = page_version(local_text) if local_text else None
    local_fp = page_build_id(local_text) if local_text else None
    print(f'  线上: {remote_version} ({remote_fp or "?"})   本地: {local_version} ({local_fp or "?"})')
    # 同版本号但构建号变了＝官方偷偷改了内容，官方站点自己就是比这个判断的
    fp_changed = bool(remote_fp and local_fp and remote_fp != local_fp)
    if fp_changed:
        print(f'  注意：版本号没变，但页面内容变了（构建号 {local_fp} -> {remote_fp}）')
    if args.check:
        if remote_version != '?' and local_version and remote_version != local_version:
            print(f'  有更新：{local_version} -> {remote_version}')
            raise SystemExit(10)
        if fp_changed:
            print('  有更新：同版本号但内容已变，需要重建（加 --force 或直接跑一遍）')
            raise SystemExit(10)
        print('  已是最新。')
        raise SystemExit(0)

    cdn = None if args.no_cdn else cdn_meta()
    # ---------- 官方站连不上时的兜底 ----------
    # 校园网/运营商把 fanguard-d.pages.dev 拦掉时，[2/6] 要下的 23 MB 官方页必然拿不到，
    # 以前会 curl 超时 + urllib 重试三次，白等两三分钟，最后还什么都没更新。
    # 本机页面一旦是打好的成品（contains FGC-TRACKER），就只同步汉化包里的脚本与词典，不重打页面。
    finished_page = ('FGC-TRACKER' in local_text) or ('fgct-js' in local_text)
    if finished_page and not remote_fp:
        print('  官方站点连不上，本机页面已是中文成品：只同步汉化包，跳过重打页面。')
        if cdn and apply_cdn_pack(cdn):
            save_state(cdn)
            print('  汉化包已同步（词典与补丁脚本），页面保持当前成品，可直接开玩。')
        else:
            print('  汉化包也没取到，本次不更新，直接用现有页面。')
        return

    if cdn:
        d = cdn.get('dictionary') or {}
        print(f"  CDN: {cdn.get('patchVer')} · 游戏 {cdn.get('gameVersion')} ({cdn.get('gameBuild')})"
              f" · 词典 名字 {d.get('names')} / 卡文 {d.get('texts')}")
    fast_path = False
    # 快速路径的前提是「本机页面已经是官方最新构建」。
    # 旧写法拿 CDN 包里的 gameBuild 当基准，一旦官方先发新页、我们还没重打汉化包，
    # 就会误判「页面已是同构建」，只换词典 -> 版本号停在旧版（1.0.78 就是这么卡住的）。
    want_build = remote_fp or ''
    cache_build = ''
    if not os.path.exists(RAW_CACHE) and os.path.exists(RAW_CACHE_GZ):
        try:
            import gzip
            with gzip.open(RAW_CACHE_GZ, 'rb') as f:
                _data = f.read()
            with open(RAW_CACHE, 'wb') as f:
                f.write(_data)
            print(f'  已从压缩缓存还原原始页（{len(_data):,} bytes）')
        except Exception as e:
            print(f'  ! 还原原始页缓存失败（{e}）')
    if os.path.exists(RAW_CACHE):
        try:
            cache_build = page_build_id(open(RAW_CACHE, encoding='utf-8').read())
        except Exception:
            cache_build = ''
    have_page = bool(want_build) and (local_fp == want_build or cache_build == want_build)
    cdn_stale = bool(want_build and (cdn or {}).get('gameBuild') and (cdn.get('gameBuild') != want_build))
    if cdn_stale and not have_page:
        print(f"  ! 云端汉化包还是旧构建（{cdn.get('gameBuild')}），官方已到 {want_build}；先整页重建，词典照旧应用。")
    if cdn and have_page:
        d = cdn.get('dictionary') or {}
        st = load_state()
        local_patch = (st.get('patchVer') or '').strip()
        want_patch = (cdn.get('patchVer') or '').strip()
        same_dict = (len(load_json('zh_names.json')) == d.get('names')
                     and len(load_json('zh_text.json')) == d.get('texts'))
        # 条目数相同 ≠ 内容相同：改译名（集团名/种族名这种同数量改字）不会改变条目数，
        # p26 -> p28 就是因为这里只比数量，被判成「已是最新」而永远下不下新词典。
        pack_changed = bool(want_patch and local_patch != want_patch)
        # 版本号相同也可能包变了（改注入逻辑不改文案）：再比一次包内脚本的 sha256
        files_stale = pack_files_stale(cdn)
        if same_dict and not pack_changed and not files_stale and os.path.exists(DIST) and not args.force:
            print(f'  已是最新（CDN {want_patch or "?"} / 构建 {want_build}，词典一致），无需下载 23MB 页面。')
            heal_game_page()
            return
        if files_stale and not pack_changed:
            print(f'  汉化包的补丁脚本比本机新（patchVer 仍是 {want_patch}，文件内容有改），重新同步 ...')
        elif same_dict and pack_changed:
            print(f'  汉化包有更新：{local_patch or "首次"} -> {want_patch}（条目数不变，内容有改），只下词典 ...')
        print('[2/6] 页面已是官方同构建（' + ('本机页' if local_fp == want_build else '原始页缓存') + '），只下载汉化包 ...')
        if (local_fp != want_build or not os.path.exists(SRC)) and os.path.exists(RAW_CACHE):
            shutil.copy2(RAW_CACHE, SRC)
            print(f'  用原始页缓存还原输入页（构建号 {cache_build or "?"}）')
        if not os.path.exists(SRC):
            print('  ! 找不到可打补丁的原始页，改走整页下载。')
            fast_path = False
        fast_path = apply_cdn_pack(cdn)
        if fast_path:
            try:
                with open(SRC, encoding='utf-8', errors='replace') as _f:
                    _src_build = page_build_id(_f.read())
            except Exception:
                _src_build = ''
            if _src_build != want_build:
                print(f'  ! 待打补丁的输入页是 {_src_build or "未知"}，不是官方 {want_build}，改走整页下载。')
                fast_path = False
        if fast_path:
            print('[3/6] 打中文补丁 ...')
            run([sys.executable, 'build_zh.py'])
            save_state(cdn)

    if not fast_path:
        print('[2/6] 下载最新页面 ...')
        raw = None
        try:
            if remote_fp:
                raw = fetch_page_mirror(remote_fp)
            if raw is None:
                raw = fetch(ORIGIN + '/', timeout=120, tries=2)
        except Exception as e:
            print(f'  官方页面拿不到（{str(e)[:90]}），本次跳过更新，仍用现有页面启动。')
            return
        text = raw.decode('utf-8', errors='replace')
        new_version = page_version(text) if remote_version == '?' else remote_version
        if remote_fp is None:
            remote_fp = page_build_id(text)
        fp_changed = bool(remote_fp and local_fp and remote_fp != local_fp)
        same = local_version is not None and new_version == local_version and not fp_changed and not args.force
        if same and os.path.exists(DIST):
            print(f'  已是最新（{new_version}），无需重建。加 --force 可强制重建。')
            names, texts = gaps(read_cards(DIST), load_json('zh_names.json'), load_json('zh_text.json'))
            if names or texts:
                print(f'  注意：当前库里仍有缺口 名字 {len(names)} / 卡文 {len(texts)}')
            return

        if os.path.exists(SRC):
            backup = os.path.join(ROOT, f'_dev/index_{local_version or "old"}.html')
            os.makedirs(os.path.dirname(backup), exist_ok=True)
            shutil.copy2(SRC, backup)
            print(f'  旧页备份: {os.path.relpath(backup, ROOT)}')
        if PAGE_ONLY and os.path.exists(GAME_PAGE):
            shutil.copy2(GAME_PAGE, GAME_PAGE + '.bak')
        with open(SRC, 'w', encoding='utf-8') as f:
            f.write(text)
        try:
            with open(RAW_CACHE, 'w', encoding='utf-8') as f:
                f.write(text)
            import gzip
            with gzip.open(RAW_CACHE_GZ, 'wb') as f:
                f.write(raw)
        except Exception as e:
            print(f'  ! 原始页缓存写入失败（{e}），不影响本次更新')
        print(f'  已下载 {len(raw):,} bytes（{new_version}）')

        if not os.path.exists(SRC):
            print('  ! 没拿到页面文件（网络中断或被安全软件拦了），本次放弃更新，仍用旧版启动。')
            return
        if cdn and not fast_path:
            # 整页下载成功但词典那一步可能单独失败（633KB 也会因抖动/校园网 502 挂掉）。
            # 这里再补一次：不下词典就重建，等于把旧词典又打一遍，页面看着更新了、卡文还是旧的。
            if apply_cdn_pack(cdn):
                fast_path = True
        print('[3/6] 打中文补丁 ...')
        run([sys.executable, 'build_zh.py'])

    if cdn:
        if fast_path:
            save_state(cdn)
        else:
            # 词典没下成：patchVer 保持旧值，让下次启动继续重试，
            # 否则「已是最新」会被写死，条目数又恰好相同的话就永远补不上。
            stale = dict(cdn)
            stale['patchVer'] = local_patch or ''
            save_state(stale, source='cdn-meta')
    print('[4/6] 检查新卡缺口 ...')
    cards = read_cards(DIST)
    zh_names, zh_text = load_json('zh_names.json'), load_json('zh_text.json')
    miss_name, miss_text = gaps(cards, zh_names, zh_text)
    print(f'  卡牌总数 {len(cards)}；缺中文名 {len(miss_name)}；缺中文卡文 {len(miss_text)}')
    if miss_name or miss_text:
        ja = {c['id']: (c.get('name') or {}).get('ja') for c in cards if c['id'] in set(miss_name + miss_text)}
        dev = os.path.join(ROOT, '_dev')
        os.makedirs(dev, exist_ok=True)
        with open(os.path.join(dev, 'new_cards_ja.json'), 'w', encoding='utf-8') as f:
            json.dump({k: ja.get(k) for k in miss_name + miss_text}, f, ensure_ascii=False, indent=1)
        print('  缺失清单已写到 _dev/new_cards_ja.json（需要补翻译）')

    print('[5/6] 更新电脑版 ...')
    if PAGE_ONLY:
        # 分发包里没有 pack/、没有 Android 工具链：只替换用户实际打开的那一个文件
        shutil.copy2(DIST, GAME_PAGE)
        print(f'  已更新 {os.path.relpath(GAME_PAGE, GAME_ROOT)}（旧文件留作 index.html.bak）')
    else:
        shutil.copy2(DIST, os.path.join(PACK_APP, 'index.html'))
        repack_zip()

    if args.apk and not PAGE_ONLY:
        print('[6/6] 重打包 APK ...')
        run([sys.executable, 'prepare_assets.py'], cwd=os.path.join(ROOT, 'android'))
        run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
             os.path.join(ROOT, 'android', 'build.ps1')])
        print('  APK: android/FANGUARD-cn.apk')
    elif PAGE_ONLY:
        print('[6/6] 分发包不含安卓打包工具链，跳过 APK')
    else:
        print('[6/6] 跳过 APK（加 --apk 重打包）')

    print('\n完成。' + ('有缺口需要补翻译。' if miss_name or miss_text else ''))


if __name__ == '__main__':
    main()
