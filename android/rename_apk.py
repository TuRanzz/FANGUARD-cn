# -*- coding: utf-8 -*-
'''把刚签好的 APK 改名为 [底版版本<ver>]FANGUARD-cn[-<suffix>].apk（ver 取自 assets/index.html）。

用法：python rename_apk.py [竖屏|横屏]
只清理 android/ 与 发布/ 里「底版 + 同后缀」的旧文件，不碰自更新版 / 工具包。
'''
import glob
import io
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(ROOT, '发布', '归档', '底版APK')
PAGE = os.path.join(HERE, 'app', 'assets', 'index.html')

suffix = sys.argv[1].strip() if len(sys.argv) > 1 else ''
tag = ('-' + suffix) if suffix else ''

ver = '1.0.unknown'
if os.path.exists(PAGE):
    m = re.search('version:"(1[.]0[.][0-9]+)"', io.open(PAGE, encoding='utf-8').read())
    if m:
        ver = m.group(1)

src = os.path.join(HERE, 'FANGUARD-cn.apk')
if not os.path.exists(src):
    cands = [q for q in glob.glob(os.path.join(HERE, '*.apk')) if os.path.getsize(q) > 100000]
    if not cands:
        raise SystemExit('no apk found')
    src = max(cands, key=os.path.getmtime)

os.makedirs(OUT, exist_ok=True)
dst = os.path.join(OUT, '[底版版本%s]FANGUARD-cn%s.apk' % (ver, tag))
if os.path.abspath(src) != os.path.abspath(dst):
    if os.path.exists(dst):
        os.remove(dst)
    os.replace(src, dst)

keep = os.path.abspath(dst)
for folder in (HERE, OUT):
    for q in glob.glob(os.path.join(folder, '*.apk')):
        base = os.path.basename(q)
        if not base.startswith('[底版版本') or 'FANGUARD-cn' not in base:
            continue
        if os.path.abspath(q) == keep:
            continue
        old_tag = '-竖屏' if '-竖屏' in base else ('-横屏' if '-横屏' in base else '')
        if old_tag == tag:
            os.remove(q)

print('APK: %s  %.2f MB' % (os.path.basename(dst), os.path.getsize(dst) / 1048576))
