#!/usr/bin/env python3
"""本地静态服务 + 网关同源转发 + E2E 安全闸（迁移版与基线各起一个，端口不同即可并行）。

页面按 location.host 取网关地址，所以本地服务把接口请求原样转给网关（同源，无 CORS）。
安全闸：dev 是共享环境，默认只放行只读请求与登录接口；会改数据的请求只有命中 allow.json 才转发，
否则直接回 {"state":"error","code":403,"msg":"E2E安全闸: ..."}，并记到 gate.log。

用法: serve.py <静态目录> <端口>
环境变量:
  E2E_GATEWAY   网关地址，默认 http://10.0.0.10:80
  E2E_WORK      工作目录（放 allow.json、gate.log、req-<端口>.log、created-<端口>.log），默认当前目录
  E2E_API_PREFIX 接口路径前缀，默认 /uw-

allow.json: {"paths": [正则...], "marker": "x8e2e", "ids": [123, ...]}
  paths   整行匹配 "METHOD path"（含查询串）的放行
  marker  请求路径或请求体里含该字符串的放行（只对建测试数据有意义；成功后返回里的数字 id 自动记进 ids）
  ids     删除/启停类请求显式带的那一个 id 在此列表中的放行
每次请求都重新读 allow.json，改它不用重启服务。
"""
import http.server, json, os, re, socketserver, sys, threading, time, urllib.error, urllib.request

root, port = sys.argv[1], int(sys.argv[2])
WORK = os.environ.get('E2E_WORK', '.')
UP = os.environ.get('E2E_GATEWAY', 'http://10.0.0.10:80')
PREFIX = os.environ.get('E2E_API_PREFIX', '/uw-')
ALLOW_FILE = os.path.join(WORK, 'allow.json')
HOP = {'connection', 'keep-alive', 'transfer-encoding', 'te', 'trailer', 'upgrade', 'proxy-authorization',
       'proxy-authenticate', 'content-length', 'host', 'accept-encoding'}
ALWAYS = [r'POST /uw-auth-center/auth/(login|refreshToken|genCaptcha|logout)(\?|$)']
# 路径里带这些词的请求即使写成 GET 也当写操作
DANGER = re.compile(r'delete|remove|clear|clean|kick|disable|enable|offline|online|reset|revoke|refresh|generate'
                    r'|apply|sync|import|force|stop|start|lock|unbind|bind|send|issue|cancel|exec|run|trigger'
                    r'|switch|toggle|init|release|renew|install|upgrade|push|pull|save|update|create|edit|modify'
                    r'|set[A-Z_/-]|batch|assign|grant|recharge|regen|rotate|publish|deploy|execute|flush|purge'
                    r'|expire|invalidate|verify|check', re.I)
lock = threading.Lock()


def allow():
    try:
        return json.load(open(ALLOW_FILE, encoding='utf8'))
    except Exception:
        return {}


def a_marker(path, body):
    m = allow().get('marker')
    return bool(m) and m in (path + ' ' + (body or ''))


def gate(method, path, body):
    line = f'{method} {path}'
    a = allow()
    if any(re.search(p, line.split('?')[0] + ('$' if '?' in line else '')) for p in ALWAYS):
        return None
    rw = method != 'GET' or DANGER.search(path.split('?')[0])
    if not rw:
        return None
    if any(re.search(p, line) for p in a.get('paths', [])):
        return None
    text = (path + ' ' + (body or ''))
    if a.get('marker') and a['marker'] in text:
        return None
    # 对"自己刚建的测试数据"的后续操作（禁用/启用/删除）：请求里出现的 id 必须全部在已记录的 id 里
    # 只认显式传入的那个 id（路径或请求体里的 id），避免把时间戳等数字误当成 id
    ids = a.get('ids', [])
    if ids and re.search(r'delete|remove|disable|enable', path, re.I):
        mine = [int(x) for x in re.findall(r'[?&]id=(\d+)', path)]
        try:
            j = json.loads(body or '{}')
            if isinstance(j, dict) and isinstance(j.get('id'), int):
                mine.append(j['id'])
            if isinstance(j, dict) and isinstance(j.get('data'), dict) and isinstance(j['data'].get('id'), int):
                mine.append(j['data']['id'])
            if isinstance(j, dict) and isinstance(j.get('data'), list):
                mine += [x['id'] for x in j['data'] if isinstance(x, dict) and isinstance(x.get('id'), int)]
        except Exception:
            pass
        if mine and all(m in ids for m in mine):
            return None
    return f'E2E安全闸: {line}'


class H(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=root, **kwargs)

    def log_message(self, *a):
        pass

    def _send(self, st, data):
        data = json.dumps(data, ensure_ascii=False).encode() if isinstance(data, (dict, list)) else data
        self.send_response(st)
        self.send_header('Content-Type', 'application/json;charset=UTF-8')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _gw(self):
        n = int(self.headers.get('Content-Length') or 0)
        body = self.rfile.read(n) if n else b''
        text = body.decode('utf8', 'replace')
        blocked = gate(self.command, self.path, text)
        if blocked:
            with lock, open(os.path.join(WORK, 'gate.log'), 'a', encoding='utf8') as f:
                f.write(f'{port} {blocked}\n')
            return self._send(200, {'state': 'error', 'code': 403, 'msg': blocked})
        req = urllib.request.Request(UP + self.path, data=body if body else None, method=self.command,
                                     headers={k: v for k, v in self.headers.items() if k.lower() not in HOP})
        try:
            r = urllib.request.urlopen(req, timeout=30)
            st, hdrs, data = r.status, r.headers, r.read()
        except urllib.error.HTTPError as e:
            st, hdrs, data = e.code, e.headers, e.read()
        except Exception as e:
            st, hdrs, data = 502, {}, ('{"state":"error","msg":"proxy: %s"}' % e).encode()
        # 带标记的写请求成功后，把返回 data 里的数字 id 记下来，供后续禁用/删除放行
        if self.command != 'GET' and a_marker(self.path, text):
            try:
                j = json.loads(data)
                if j.get('state') == 'success':
                    d = j.get('data')
                    newids = [int(x) for x in re.findall(r'\d{3,}', json.dumps(d)) if int(x) < 10 ** 12] if d is not None else []
                    if newids:
                        with lock:
                            a = allow()
                            a['ids'] = sorted(set(a.get('ids', [])) | set(newids))
                            json.dump(a, open(ALLOW_FILE, 'w'))
                            open(os.path.join(WORK, f'created-{port}.log'), 'a').write(
                                f"{time.strftime('%H:%M:%S')} {self.path.split('?')[0]} -> ids {newids}\n")
            except Exception:
                pass
        with lock, open(os.path.join(WORK, f'req-{port}.log'), 'a', encoding='utf8') as f:
            pth = self.path.split('?')[0]
            tail = '' if self.command == 'GET' or b'"state":"success"' in data[:40] else ' ' + data[:160].decode('utf8', 'replace')
            f.write(f"{time.strftime('%H:%M:%S')} {self.command} {pth} {st} {len(data)}" + tail + '\n')
        self.send_response(st)
        for k, v in hdrs.items():
            if k.lower() not in HOP | {'content-encoding'}:
                self.send_header(k, v)
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path.startswith(PREFIX):
            return self._gw()
        super().do_GET()

    do_POST = do_PUT = do_DELETE = do_PATCH = do_OPTIONS = _gw


class S(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


print(f'serve {root} on http://127.0.0.1:{port} -> {UP} (work {os.path.abspath(WORK)})', flush=True)
S(('127.0.0.1', port), H).serve_forever()
