# -*- coding: utf-8 -*-
"""打「汉化包」并生成可直接上传 EdgeOne Makers 的站点目录。

产物：
  发布/汉化包/cn-patch-<patchVer>-<sha8>.zip   不可变，长缓存
  发布/汉化包/latest.json                      每次都变，不缓存
  发布/EdgeOne-汉化包/                         整目录拖到 Makers「直接上传」
    index.html
    cn/latest.json
    cn/manifest.json
    cn/cn-patch-*.zip
    _headers

用法： python pack_zhpkg.py [--out 目录] [--no-site]
"""
import argparse
import datetime
import hashlib
import io
import json
import os
import re
import zipfile

ROOT = os.path.dirname(os.path.abspath(__file__))
DICT = [
    'zh_names.json', 'zh_text.json', 'zh_ui.json', 'zh_extra.json',
    'zh_labels.json', 'zh_labels_misc.json', 'zh_labels_races_1.json',
    'zh_labels_races_2.json', 'zh_ko_fallback.json',
]
SCRIPTS = ['build_zh.py', os.path.join('selfupdate', 'patch.js')]
# 更新器自己也要能随包升级：老包的「只比条目数」逻辑 bug 就是这么修掉的
# zip 内路径 -> 仓库内源文件
EXTRA = {
    'selfupdate/update.py': 'update.py',
    'selfupdate/serve.ps1': os.path.join('pack', '工具', 'serve.ps1'),
    # 启动器本体：热更新时随包覆盖到 工具\boot.ps1，然后 serve.ps1 提示「立即重启生效」
    'selfupdate/boot.ps1': os.path.join('pack', '工具', 'boot.ps1'),
    # 锚点规则表（p64-anchors）：客户端从 cn/patch-rules.json 取，决定每条锚点容忍几处
    'patch-rules.json': os.path.join('pack', '工具', 'patch-rules.json'),
}

SITE_INDEX_TPL = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>FANGUARD 汉化包</title>
<style>
 body{margin:0;background:#0f1420;color:#e6edf3;font:15px/1.7 system-ui,"Microsoft YaHei",sans-serif}
 main{max-width:760px;margin:0 auto;padding:40px 20px}
 h1{font-size:22px;margin:0 0 4px} .sub{color:#8b98a9;font-size:13px;margin-bottom:24px}
 .card{background:#161d2b;border:1px solid #263043;border-radius:12px;padding:18px 20px;margin:14px 0}
 code{background:#0b1017;border:1px solid #222c3c;border-radius:6px;padding:1px 6px;font-size:13px}
 a{color:#4da3ff}
 .kv{display:grid;grid-template-columns:88px 1fr;gap:6px 12px;margin-top:10px;font-size:14px}
 .kv b{color:#8b98a9;font-weight:400}
 .live{color:#4dd08a}
</style></head><body><main>
<h1>FANGUARD 汉化包</h1>
<div class="sub">仅含中文词典与补丁脚本，游戏本体由客户端自行从官方获取。</div>
<div class="card">
  <div><b>当前版本</b></div>
  <div class="kv">
    <b>补丁版本</b><span class="live" id="pv">__PATCH__</span>
    <b>游戏版本</b><span id="gv">__GAME__（构建号 __BUILD__）</span>
    <b>词典条目</b><span id="dic">__DIC__</span>
    <b>包文件</b><span><code id="pkg">__PKG__</code></span>
    <b>包大小</b><span id="sz">__SZ__</span>
    <b>sha256</b><span><code id="sha">__SHA__</code></span>
    <b>部署时间</b><span id="ts">__TS__</span>
  </div>
  <div class="sub" style="margin:10px 0 0">这一栏由页面实时读取 <code>cn/latest.json</code> 覆盖；数字与本行不一致时，说明浏览器看的是旧缓存。</div>
</div>
<div class="card">
  <div><b>客户端入口</b></div>
  <div style="margin-top:8px"><a href="cn/latest.json">cn/latest.json</a> —— 版本清单（不缓存）</div>
  <div style="margin-top:4px"><a href="cn/manifest.json">cn/manifest.json</a> —— 同上，人工查看用</div>
  <div style="margin-top:4px"><code>cn/cn-patch_&lt;底包版本&gt;-&lt;patchVer&gt;-&lt;sha8&gt;.zip</code> —— 汉化包本体</div>
</div>
<div class="card">
  <div><b>说明</b></div>
  <div style="margin-top:8px">· <code>latest.json</code> 必须不缓存，其余文件按文件名版本号长缓存。</div>
  <div>· 本页只是给浏览器的落点，客户端只读 <code>cn/latest.json</code>。</div>
</div>
<script>
fetch('cn/latest.json',{cache:'no-store'}).then(r=>r.json()).then(d=>{
  const p=d.package||{}, dic=d.dictionary||{};
  document.getElementById('pv').textContent=d.patchVer||'-';
  document.getElementById('gv').textContent=(d.gameVersion||'-')+'（构建号 '+(d.gameBuild||'-')+'）';
  document.getElementById('dic').textContent='名 '+(dic.names||'-')+' / 文 '+(dic.texts||'-');
  document.getElementById('pkg').textContent=p.file||'-';
  document.getElementById('sz').textContent=(p.bytes||0).toLocaleString()+' B';
  document.getElementById('sha').textContent=(p.sha256||'').slice(0,16)+'…';
  document.getElementById('ts').textContent=new Date().toLocaleString('zh-CN',{hour12:false});
}).catch(()=>{});
</script>
</main></body></html>
"""


def site_index(latest):
    pkg = latest.get('package') or {}
    dic = latest.get('dictionary') or {}
    ts = latest.get('builtAt') or '（见 latest.json）'
    return (SITE_INDEX_TPL
            .replace('__PATCH__', str(latest.get('patchVer') or '-'))
            .replace('__GAME__', str(latest.get('gameVersion') or '-'))
            .replace('__BUILD__', str(latest.get('gameBuild') or '-'))
            .replace('__DIC__', f"名 {dic.get('names', '-')} / 文 {dic.get('texts', '-')}")
            .replace('__PKG__', str(pkg.get('file') or '-'))
            .replace('__SZ__', f"{pkg.get('bytes', 0):,} B")
            .replace('__SHA__', str(pkg.get('sha256') or '')[:16] + '…')
            .replace('__TS__', str(ts)))

SITE_HEADERS = """/cn/latest.json
  Cache-Control: no-store
/cn/manifest.json
  Cache-Control: no-store
/cn/*.zip
  Cache-Control: public, max-age=31536000, immutable
/cn/patch-ext.js
  Cache-Control: no-store
/cn/patch-rules.json
  Cache-Control: no-store
/cn/patch.js
  Cache-Control: no-store
/cn/guide.js
  Cache-Control: no-store
"""


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def read_text(path):
    return io.open(path, encoding='utf-8').read()


def write_text(path, text):
    io.open(path, 'w', encoding='utf-8', newline='\n').write(text)


def patch_ver():
    p = os.path.join(ROOT, 'selfupdate', 'app', 'src', 'com', 'fanguard', 'cn', 'MainActivity.java')
    m = re.search(r'PATCH_VER\s*=\s*"([^"]+)"', read_text(p))
    return m.group(1) if m else 'unknown'


def game_version():
    for rel in ('dist/index.html', 'index.html'):
        f = os.path.join(ROOT, rel)
        if os.path.exists(f):
            m = re.search(r'version:"([0-9][^"]*)"', read_text(f))
            if m:
                return m.group(1)
    return 'unknown'


def build_id():
    f = os.path.join(ROOT, 'dist', 'index.html')
    if not os.path.exists(f):
        return None
    t = read_text(f)
    m = (re.search(r'new BrowserNetwork\(service,"([0-9a-f]{16})', t)
         or re.search(r'__build\s*=\s*\{\s*fingerprint\s*:\s*"([0-9a-f]{16})', t)
         or re.search(r'vanguard-browser-([0-9a-f]{16})', t))
    return m.group(1) if m else None


def emit_site(out_dir):
    """生成可整目录上传的静态站点（EdgeOne Makers / Pages 通用）。"""
    root = os.path.abspath(os.path.join(out_dir, '..', 'EdgeOne-汉化包'))
    cn = os.path.join(root, 'cn')
    os.makedirs(cn, exist_ok=True)

    latest = json.loads(read_text(os.path.join(out_dir, 'latest.json')))
    keep = latest['package']['file']
    for name in os.listdir(cn):
        if name.endswith('.zip') and name != keep:
            os.remove(os.path.join(cn, name))
    for name in (keep, 'latest.json', 'manifest.json'):
        io.open(os.path.join(cn, name), 'wb').write(
            io.open(os.path.join(out_dir, name), 'rb').read())

    # 扩展脚本（p37-remote）：手机版 /patch-ext.js 走这里，文件名无版本号，必须不缓存
    ext_src = os.path.join(ROOT, 'pack', '工具', 'ext', 'patch-ext.js')
    if os.path.exists(ext_src):
        io.open(os.path.join(cn, 'patch-ext.js'), 'wb').write(io.open(ext_src, 'rb').read())
    # 锚点规则表（p64-anchors）：几百字节，客户端启动取一份；官方改页面只换这份
    rul_src = os.path.join(ROOT, 'pack', '工具', 'patch-rules.json')
    if os.path.exists(rul_src):
        io.open(os.path.join(cn, 'patch-rules.json'), 'wb').write(io.open(rul_src, 'rb').read())
    # 云端补丁器 / 引导页（p82-shell）：手机版新壳从云端取，取不到自动回退 APK 内置；名字无版本号，必须不缓存
    pj_src = os.path.join(ROOT, 'selfupdate', 'patch.js')
    if os.path.exists(pj_src):
        io.open(os.path.join(cn, 'patch.js'), 'wb').write(io.open(pj_src, 'rb').read())
    gd_src = os.path.join(ROOT, 'selfupdate', 'guide.js')
    if os.path.exists(gd_src):
        io.open(os.path.join(cn, 'guide.js'), 'wb').write(io.open(gd_src, 'rb').read())

    write_text(os.path.join(root, 'index.html'), site_index(latest))
    write_text(os.path.join(root, '_headers'), SITE_HEADERS)

    total = 0
    print('站点目录 %s' % root)
    for dirpath, _, files in os.walk(root):
        for f in sorted(files):
            fp = os.path.join(dirpath, f)
            size = os.path.getsize(fp)
            total += size
            print('   %-52s %8d B' % (os.path.relpath(fp, root), size))
    print('   合计 %.0f KB' % (total / 1024.0))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default=os.path.join(ROOT, '发布', '汉化包'))
    ap.add_argument('--no-site', action='store_true', help='只出包，不生成站点目录')
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)

    files = {}
    for rel in DICT + SCRIPTS:
        p = os.path.join(ROOT, rel)
        if not os.path.exists(p):
            print('跳过缺失文件:', rel)
            continue
        files[rel.replace(os.sep, '/')] = io.open(p, 'rb').read()
    for ins, src in EXTRA.items():
        p = os.path.join(ROOT, src)
        if not os.path.exists(p):
            print('跳过缺失文件:', src)
            continue
        _data = io.open(p, 'rb').read()
        # Windows PowerShell 5.1 会把无 BOM 的 UTF-8 当 ANSI 读：中文串乱码 → 解析失败 → 启动秒退
        if ins.lower().endswith('.ps1') and _data[:3] != b'\xef\xbb\xbf':
            _data = b'\xef\xbb\xbf' + _data
        files[ins.replace(os.sep, '/')] = _data

    names = json.loads(files['zh_names.json'].decode('utf-8'))
    texts = json.loads(files['zh_text.json'].decode('utf-8'))
    pv, gv, bid = patch_ver(), game_version(), build_id()

    # digest 必须覆盖包里的一切，连「更新说明」和扩展脚本也要算进去：否则 notes 改了包名不变，
    # 云端按文件名长缓存的旧 zip 就会和新 latest.json 里的 sha256 对不上。
    try:
        with io.open(os.path.join(ROOT, 'pack_notes.json'), 'r', encoding='utf-8-sig') as _nf:
            _notes_probe = json.load(_nf).get(pv) or {}
    except Exception:
        _notes_probe = {}
    _seed = json.dumps(_notes_probe, ensure_ascii=False, sort_keys=True).encode('utf-8')
    _ext_p = os.path.join(ROOT, 'pack', '工具', 'ext', 'patch-ext.js')
    if os.path.exists(_ext_p):
        _seed += io.open(_ext_p, 'rb').read()
    for _extra_p in (os.path.join(ROOT, 'selfupdate', 'patch.js'), os.path.join(ROOT, 'selfupdate', 'guide.js')):
        if os.path.exists(_extra_p):
            _seed += io.open(_extra_p, 'rb').read()
    digest = sha256(b''.join(files[k] for k in sorted(files)) + _seed)[:8]
    zip_name = 'cn-patch_%s-%s-%s.zip' % (gv, pv, digest)  # 底包版本-补丁版本-sha8
    zip_path = os.path.join(args.out, zip_name)

    manifest = {
        'schema': 1,
        'patchVer': pv,
        'gameVersion': gv,
        'gameBuild': bid,
        'dictionary': {'names': len(names), 'texts': len(texts)},
        'package': {'file': zip_name, 'bytes': 0, 'sha256': ''},
        'files': {k: {'bytes': len(files[k]), 'sha256': sha256(files[k])} for k in sorted(files)},
        'generatedAt': datetime.datetime.now().astimezone().isoformat(timespec='seconds'),
    }

    # ---- 更新说明（手机弹窗 / 电脑 cmd 都读这几行）与云端扩展脚本 ----
    notes_all = {}
    try:
        with io.open(os.path.join(ROOT, 'pack_notes.json'), 'r', encoding='utf-8-sig') as nf:
            notes_all = json.load(nf)
    except Exception as ex:
        print('跳过更新说明:', ex)
    cur_note = notes_all.get(pv) or {}
    note_items = cur_note.get('items') or []
    manifest['notes'] = {'ver': pv, 'date': cur_note.get('date', ''), 'items': note_items}
    manifest['notesText'] = '\n'.join('%d. %s' % (i + 1, s) for i, s in enumerate(note_items))

    ext_src = os.path.join(ROOT, 'pack', '工具', 'ext', 'patch-ext.js')
    if os.path.exists(ext_src):
        eb = io.open(ext_src, 'rb').read()
        em = re.search(rb"__FGEXT_VER\s*=\s*'([^']+)'", eb)
        manifest['extVer'] = em.group(1).decode('utf-8') if em else 'ext'
        manifest['extSha256'] = sha256(eb)
        manifest['extBytes'] = len(eb)

    rul_src = os.path.join(ROOT, 'pack', '工具', 'patch-rules.json')
    if os.path.exists(rul_src):
        rb2 = io.open(rul_src, 'rb').read()
        try:
            manifest['rulesVer'] = json.loads(rb2.decode('utf-8')).get('ver') or 'rules'
        except Exception:
            manifest['rulesVer'] = 'rules'
        manifest['rulesSha256'] = sha256(rb2)
        manifest['rulesBytes'] = len(rb2)

    # ---- 手机壳子云化（p82-shell）：补丁器 / 引导页可云端替换；minShell 握手提示去 GitHub 下新版 APK ----
    pj_src2 = os.path.join(ROOT, 'selfupdate', 'patch.js')
    if os.path.exists(pj_src2):
        pb = io.open(pj_src2, 'rb').read()
        manifest['patchJsSha256'] = sha256(pb)
        manifest['patchJsBytes'] = len(pb)
    gd_src2 = os.path.join(ROOT, 'selfupdate', 'guide.js')
    if os.path.exists(gd_src2):
        gb = io.open(gd_src2, 'rb').read()
        manifest['guideSha256'] = sha256(gb)
        manifest['guideBytes'] = len(gb)
    # 老 APK 不读这两个字段；新 APK（SHELL_API=2）读 minShell：云端要求更低时为 1（不弹窗），更高才提示更新。
    manifest['minShell'] = 2
    manifest['apkUrl'] = 'https://github.com/TuRanzz/FANGUARD-cn/releases'
    manifest['apkNote'] = '云端汉化框架已升级，这个手机版 App 的框架版本太旧了。点「去下载」打开 GitHub 发布页，下载新版 APK 覆盖安装即可（卡组与存档保留，不用卸载）。'
    manifest['shellApi'] = 2

    with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for k in sorted(files):
            z.writestr(k, files[k])
        z.writestr('manifest.json', json.dumps(manifest, ensure_ascii=False, indent=1))

    raw = io.open(zip_path, 'rb').read()
    manifest['package'] = {'file': zip_name, 'bytes': len(raw), 'sha256': sha256(raw)}
    payload = json.dumps(manifest, ensure_ascii=False, indent=1) + '\n'
    write_text(os.path.join(args.out, 'latest.json'), payload)
    write_text(os.path.join(args.out, 'manifest.json'), payload)

    print('patchVer %s | game %s (%s) | 词典 %d / %d' % (pv, gv, bid, len(names), len(texts)))
    print('zip  %s  %s bytes  sha256 %s...' % (zip_name, format(len(raw), ','), sha256(raw)[:16]))
    if not args.no_site:
        emit_site(args.out)


if __name__ == '__main__':
    main()
