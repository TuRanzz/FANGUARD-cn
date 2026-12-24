"""把 aapt2 产出的 base.apk 与 d8 产出的 classes.dex 合成一个未对齐的 APK。

只用标准库：aapt2 link 已经把资源、清单和 assets 放进 base.apk，
这里补上 classes.dex（以及 dex 目录里可能有的 classes2.dex 等）。
"""
import os
import shutil
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
BUILD = os.path.join(HERE, 'build')
BASE = os.path.join(BUILD, 'base.apk')
DEXDIR = os.path.join(BUILD, 'dex')
OUT = os.path.join(BUILD, 'unaligned.apk')

# 已经有压缩方式的资源不要重复压缩，dex 必须是 STORED 或 DEFLATED 都行（zipalign 会处理对齐）。
SKIP = {'classes.dex'}


def main():
    if not os.path.exists(BASE):
        sys.exit('base.apk missing')
    dex_files = sorted(f for f in os.listdir(DEXDIR) if f.endswith('.dex')) if os.path.isdir(DEXDIR) else []
    if not dex_files:
        sys.exit('no dex produced by d8')

    with zipfile.ZipFile(BASE) as zin, zipfile.ZipFile(OUT, 'w', zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            zout.writestr(item, data)
        for name in dex_files:
            with open(os.path.join(DEXDIR, name), 'rb') as f:
                data = f.read()
            info = zipfile.ZipInfo(name, date_time=(2024, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            zout.writestr(info, data)
            print(f'  + {name} {len(data):,} bytes')

    print(f'packed {OUT} ({os.path.getsize(OUT):,} bytes)')
    for bad in SKIP:
        if bad not in dex_files:
            print(f'  warning: {bad} not found in {DEXDIR}')


if __name__ == '__main__':
    main()
