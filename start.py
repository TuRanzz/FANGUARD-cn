# -*- coding: utf-8 -*-
"""启动 FANGUARD 简体中文版（开发用；给朋友的成品走 pack\\启动汉化版.cmd）。

在 `dist` 目录上起一个本地 HTTP 服务（浏览器不允许 file:// 页面加载网络资源），
并实现游戏原生的 /decks、/seat 接口，把卡组存成 decks\\ 下的 JSON 文件
（这样换端口、换浏览器、重装都不会丢卡组）。关掉这个窗口即停止服务。
"""
import hashlib
import http.server
import json
import os
import re
import socket
import sys
import threading
import webbrowser

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, 'dist')
DECKS = os.path.join(HERE, 'decks')
SEAT = os.path.join(HERE, 'seat.json')
if not os.path.exists(os.path.join(ROOT, 'index.html')):
    sys.exit('找不到 dist/index.html，请先运行 build_zh.py 生成汉化版。')


def free_port(start=8848):
    for port in range(start, start + 50):
        with socket.socket() as s:
            if s.connect_ex(('127.0.0.1', port)) != 0:
                return port
    raise SystemExit('没有可用端口')


def deck_path(name):
    safe = re.sub(r'[\\/:*?"<>|\r\n\t]', '_', name).strip().rstrip('.')[:60] or 'deck'
    digest = hashlib.sha1(name.encode('utf-8')).hexdigest()[:8].upper()
    return os.path.join(DECKS, f'{safe}-{digest}.json')


def read_decks():
    out = []
    if not os.path.isdir(DECKS):
        return out
    for fn in sorted(os.listdir(DECKS)):
        if not fn.lower().endswith('.json'):
            continue
        try:
            with open(os.path.join(DECKS, fn), encoding='utf-8') as f:
                deck = json.load(f)
            if isinstance(deck, dict) and deck.get('name'):
                out.append(deck)
        except Exception:
            pass
    return out


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=ROOT, **kw)

    def end_headers(self):
        self.send_header('Cache-Control', 'no-store')
        super().end_headers()

    def log_message(self, fmt, *args):
        pass

    def send_json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def body_json(self):
        length = int(self.headers.get('Content-Length') or 0)
        if length <= 0:
            return None
        try:
            return json.loads(self.rfile.read(length).decode('utf-8'))
        except Exception:
            return None

    def route_decks(self, path, method):
        """返回 True 表示已经处理完（不再走静态文件）。"""
        if path == '/decks' and method == 'GET':
            os.makedirs(DECKS, exist_ok=True)
            self.send_json({'kind': 'vanguard-deck-folder', 'decks': read_decks()})
            return True
        if path == '/decks/save' and method == 'POST':
            os.makedirs(DECKS, exist_ok=True)
            payload = self.body_json() or {}
            deck = payload.get('deck')
            name = (deck or {}).get('name') if isinstance(deck, dict) else None
            if not name:
                self.send_json({'error': 'deck name required'}, 400)
                return True
            with open(deck_path(name), 'w', encoding='utf-8') as f:
                json.dump(deck, f, ensure_ascii=False)
            self.send_json({'ok': True})
            return True
        if path == '/decks/delete' and method == 'POST':
            payload = self.body_json() or {}
            name = payload.get('name')
            if name:
                target = deck_path(str(name))
                if os.path.exists(target):
                    os.remove(target)
            self.send_json({'ok': True})
            return True
        if path == '/seat' and method == 'GET':
            seat = None
            if os.path.exists(SEAT):
                try:
                    with open(SEAT, encoding='utf-8') as f:
                        seat = json.load(f)
                except Exception:
                    seat = None
            self.send_json({'kind': 'vanguard-seat-store', 'seat': seat})
            return True
        if path == '/seat/save' and method == 'POST':
            payload = self.body_json() or {}
            with open(SEAT, 'w', encoding='utf-8') as f:
                json.dump(payload.get('seat'), f, ensure_ascii=False)
            self.send_json({'ok': True})
            return True
        if path == '/seat/clear' and method == 'POST':
            if os.path.exists(SEAT):
                os.remove(SEAT)
            self.send_json({'ok': True})
            return True
        if path == '/alive':
            body = b'retry: 15000\n\n'
            self.send_response(200)
            self.send_header('Content-Type', 'text/event-stream; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return True
        return False

    def do_GET(self):
        if self.route_decks(self.path.split('?')[0], 'GET'):
            return
        super().do_GET()

    def do_HEAD(self):
        if self.route_decks(self.path.split('?')[0], 'GET'):
            return
        super().do_HEAD()

    def do_POST(self):
        if self.route_decks(self.path.split('?')[0], 'POST'):
            return
        self.send_error(404)


def main():
    port = free_port()
    url = f'http://127.0.0.1:{port}/'
    httpd = http.server.ThreadingHTTPServer(('127.0.0.1', port), Handler)
    print('=' * 56)
    print('  FANGUARD 简体中文版')
    print(f'  地址：{url}')
    print(f'  卡组保存在：{DECKS}')
    print('  卡图与卡牌数据库按需从官方站加载，需要联网。')
    print('  关闭本窗口即退出。')
    print('=' * 56)
    if not os.environ.get('FANGUARD_NO_BROWSER'):
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print('\n已退出。')


if __name__ == '__main__':
    main()
