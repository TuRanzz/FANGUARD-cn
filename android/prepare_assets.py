"""把 dist/index.html 复制成 Android 的 assets 页面，只放宽 CSP 的图源与连接源。

原页面在 https://fanguard-d.pages.dev/ 下是 'self' 语义，装进 app 后页面来源变成
file:///android_asset/，所以 img-src / connect-src 里写死的官方域名要换成允许任意 https。
"""
import io
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, '..', 'dist', 'index.html')
OUT_DIR = os.path.join(HERE, 'app', 'assets')
OUT = os.path.join(OUT_DIR, 'index.html')


def main():
    s = io.open(SRC, encoding='utf-8').read()
    m = re.search(r'<meta http-equiv="Content-Security-Policy" content="([^"]*)">', s)
    if not m:
        raise SystemExit('CSP meta not found')
    old = m.group(1)
    new = old
    new = new.replace(
        "img-src 'self' data: blob: file: https://fanguard-d.pages.dev",
        "img-src 'self' data: blob: file: https:")
    new = re.sub(r"connect-src [^;]*;",
                 "connect-src 'self' https: wss: http://127.0.0.1:* ws://127.0.0.1:*;",
                 new)
    if new == old:
        raise SystemExit('CSP was not widened — check the meta tag')
    s = s.replace(old, new, 1)
    os.makedirs(OUT_DIR, exist_ok=True)
    with io.open(OUT, 'w', encoding='utf-8', newline='\n') as f:
        f.write(s)
    print(f'assets/index.html {len(s):,} chars')
    print('connect-src:', re.search(r"connect-src [^;]*;", new).group(0))


if __name__ == '__main__':
    main()
