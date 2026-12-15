#!/usr/bin/env python3
"""H5 对照验证工具（无头 Chrome + CDP，仅标准库；拼图与像素比对另需 Pillow）。
迁移版记作 X、基线（uni-app 的 main 构建）记作 B。X 与 B 的调试端口、缓存目录互不相干，可以并行跑。

环境变量（X/B 各自的地址与账号）:
  XORIGIN/BORIGIN   必填，如 http://127.0.0.1:18742（serve.py 起的本地服务）
  E2E_ROLE          root | ops（与 mkacct.py 的预设对应，默认 root）
  E2E_NOLOGIN=1    不登录（没有可用测试账号的工程，只比对公开页面）
  XUSER/BUSER       默认 x8-e2e-<角色> / x8-e2e-<角色>b
  XPWFILE/BPWFILE   密码文件，默认 <E2E_WORK>/<账号>.pw
  E2E_WORK          工作目录（结果、缓存、日志），默认 ./e2e-work
  E2E_TIMEOUT       单个浏览器进程的总超时秒数，默认 1800，到点直接退出
  E2E_API_PREFIX    接口路径前缀，默认 /uw-
  E2E_READY         登录后"首页已就绪"的文本正则，默认 MSC管理中心|账户管理|管理菜单|工作台|常用工具
  CHROME            Chrome 可执行文件路径

子命令（<side> = X | B | XB，XB 表示两版并行各跑一遍）:
  scenario  <steps.json> <side> [--mobile] [--shots 目录]      按步骤文件操作并打印每步结果
  pair      <steps.json> <tag> [--mobile]                       两版跑同一份步骤，截图左右拼接并给出差异比例
  sweep     <pages.json> <first> <last> <side>                  全页面点击扫描（点每个可点元素，记录请求/路由/新文本/报错）
  sweepcmp  [页号 ...]                                           比对两版的点击扫描结果
  geo       <pages.json> <side> [页号,页号] [--mobile]           量首屏每个文字块的位置、尺寸、字号、字重
  recheck   <pages.json> <页号,页号> [--mobile]                  只对指定页做"量取 + 比对"（结果在 out/geo-sub）
  geocmp    [pages.json] [--mobile] [--sub]                      比对两版的几何量取结果
  ovf       <pages.json> <side>                                  找溢出的文字块
  ovfcmp    [pages.json]                                         比对两版的溢出结果
  shots     <pages.json> <side> [页号,页号] [--mobile]        逐页首屏截图
  shotcmp   [pages.json] [--mobile]                              比对两版首屏像素
  chain     <nav> <text>                                         打印某段文字（精确匹配）所在元素的祖先链，两版对照
  why       <pages.json> <页号,页号> [--mobile]                 位置不同的文字块按"哪一级容器的什么属性不同"归类计数（修布局差异先看这个）
  mbmt      <工程目录>                                            静态扫描：mb-[..] 的 view 后紧跟 mt-[..] 的 view（外边距折叠差异高发处）

--mobile：微信 iPhone UA + 触摸模拟。第三方组件按 UA 分手机/电脑布局，验证必须两个口径都跑。
"""
import base64, difflib, json, os, random, re, shutil, signal, socket, struct, subprocess, sys, threading, time, urllib.request

W = os.path.abspath(os.environ.get('E2E_WORK', 'e2e-work'))
CHROME = os.environ.get('CHROME', '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')
PREFIX = os.environ.get('E2E_API_PREFIX', '/uw-')
READY = os.environ.get('E2E_READY', 'MSC管理中心|账户管理|管理菜单|工作台|常用工具')
TIMEOUT = int(os.environ.get('E2E_TIMEOUT', '1800'))
SIDES = ('X', 'B')
MOBILE_UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 16_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) "
             "Mobile/15E148 MicroMessenger/8.0.40(0x18002831) NetType/WIFI Language/zh_CN")

JS_HELPERS = r'''
const __vis = e => { const r = e.getBoundingClientRect(); const s = getComputedStyle(e); return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
const __leafs = () => [...document.querySelectorAll('body *')].filter(e => e.children.length === 0 && __vis(e));
const __lines = () => document.body.innerText.split('\n').map(s => s.trim()).filter(Boolean);
const __key = e => e.tagName + '|' + (e.className || '') + '|' + (e.innerText || e.textContent || '').trim().replace(/\s+/g, ' ').slice(0, 40);
const __cands = () => {
  const set = new Set();
  for (const l of __leafs()) { let t = l; for (let i = 0; t && i < 4; i++, t = t.parentElement) { if (__clickable(t)) { set.add(t); break; } } }
  for (const e of document.querySelectorAll('body *')) { if (/^(INPUT|TEXTAREA|UNI-SWITCH|SWITCH)$/.test(e.tagName) && __vis(e)) set.add(e); }
  const arr = [...set].filter(__vis); const seen = {}; const out = [];
  for (const e of arr) { const k = __key(e); seen[k] = (seen[k] || 0) + 1; out.push([k + '#' + seen[k], e]); }
  return out;
};
const __clickable = e => {
  if (getComputedStyle(e).cursor === 'pointer') return true;
  if (/button/i.test(e.tagName)) return true;
  let n = e; for (let i = 0; n && i < 4; i++, n = n.parentElement) {
    const p = n.__vueParentComponent;
    if (p && p.vnode && p.vnode.props) { const ks = Object.keys(p.vnode.props); if (ks.some(k => /^on(Click|Tap|Longpress|LongPress)$/.test(k))) return true; }
  }
  return false;
};
const __t = txt => __leafs().find(e => (e.textContent || '').trim() === txt);
/* 按文本点：取叶子元素向上最近的"可点"祖先来点（等价于用户点这个字） */
const __ct = (txt, re) => { const l = __leafs().find(e => (re ? re.test((e.textContent || '').trim()) : (e.textContent || '').trim() === txt)); if (!l) return null; let t = l; for (let i = 0; t && i < 4; i++, t = t.parentElement) { if (__clickable(t)) break; } (t || l).scrollIntoView({ block: 'center' }); (t || l).click(); return (t || l).tagName + '.' + ((t || l).className || '').toString().slice(0, 50); };
const __find = key => { const c = __cands(); return (c.find(x => x[0] === key) || [])[1]; };
const __diff = (a, b) => { const s = new Set(a); return b.filter(x => !s.has(x)); };
'''

# 每个可见文字块：[文本#序号, left, top, width, height, fontSize, fontWeight]
GEO_JS = r"""
const out=[]; const seen=new Map();
for(const e of document.querySelectorAll('body *')){ if(e.children.length) continue; const t=(e.textContent||'').trim(); if(!t) continue; const b=e.getBoundingClientRect(); if(b.width<1||b.height<1||b.top>=900) continue; const c=getComputedStyle(e); const key=t.slice(0,40); const k=key+'#'+(seen.get(key)||0); seen.set(key,(seen.get(key)||0)+1); out.push([k,Math.round(b.left*10)/10,Math.round(b.top*10)/10,Math.round(b.width*10)/10,Math.round(b.height*10)/10,c.fontSize,c.fontWeight]); }
return out;
"""
# 溢出的文字块：文本 left top width 父宽 祖父宽
OVF_JS = r"""
const out=[];
for(const e of document.querySelectorAll('body *')){ if(e.children.length) continue; const t=(e.textContent||'').trim(); if(!t) continue; const b=e.getBoundingClientRect(); if(b.width<1||b.height<1||b.top>=900) continue; const p=e.parentElement.getBoundingClientRect(); const pp=e.parentElement.parentElement?e.parentElement.parentElement.getBoundingClientRect():p; const lim=Math.max(p.right, pp.right)+1.5; const ov=(b.right>lim) || (e.scrollWidth>e.clientWidth+1 && e.clientWidth>0); if(ov) out.push([t.slice(0,36), Math.round(b.left), Math.round(b.top), Math.round(b.width), Math.round(p.width), Math.round(pp.width)].join(' ')); }
return out;
"""
CHAIN_JS = r"""
const leafs=[...document.querySelectorAll('body *')].filter(e=>e.children.length===0 && (e.textContent||'').trim()===TXT);
const r=e=>{const b=e.getBoundingClientRect();return [Math.round(b.left),Math.round(b.top),Math.round(b.width),Math.round(b.height)].join(',')};
return leafs.slice(0,4).map(e=>{ const out=[]; let p=e; for(let i=0;i<11&&p;i++){ const c=getComputedStyle(p); out.push(p.tagName+'.'+String(p.className).slice(0,44)+' '+r(p)+' fs='+c.fontSize+' disp='+c.display+' m='+c.marginTop+'/'+c.marginBottom+' p='+c.paddingTop+'/'+c.paddingBottom); p=p.parentElement;} return out; });
"""


def side(k):
    o = os.environ.get(k + 'ORIGIN')
    if not o:
        sys.exit(f'缺环境变量 {k}ORIGIN')
    role = os.environ.get('E2E_ROLE', 'root')          # root | ops，与 mkacct.py 的预设对应
    return o.rstrip('/'), os.environ.get(k + 'USER', 'x8-e2e-' + role + ('' if k == 'X' else 'b'))


def pwfile(k):
    return os.environ.get(k + 'PWFILE') or os.path.join(W, side(k)[1] + '.pw')


def outdir(name):
    d = os.path.join(W, 'out', name)
    os.makedirs(d, exist_ok=True)
    return d


class WS:
    def __init__(self, url):
        _, rest = url.split("://")
        hostport, path = rest.split("/", 1)
        host, port = hostport.split(":")
        self.s = socket.create_connection((host, int(port)), timeout=60)
        key = base64.b64encode(os.urandom(16)).decode()
        self.s.sendall((f"GET /{path} HTTP/1.1\r\nHost: {hostport}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                        f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            buf += self.s.recv(4096)
        assert b" 101 " in buf.split(b"\r\n")[0]
        self.buf = buf.split(b"\r\n\r\n", 1)[1]
        self.id = 0
        self.events = []

    def _frame(self, data):
        head = bytearray([0x81])
        n = len(data)
        if n < 126:
            head.append(0x80 | n)
        elif n < 65536:
            head.append(0x80 | 126); head += struct.pack(">H", n)
        else:
            head.append(0x80 | 127); head += struct.pack(">Q", n)
        mask = os.urandom(4)
        return bytes(head) + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data))

    def _read(self, n):
        while len(self.buf) < n:
            chunk = self.s.recv(1 << 20)
            if not chunk:
                raise EOFError
            self.buf += chunk
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def recv(self):
        parts = []
        while True:
            b1, b2 = self._read(2)
            n = b2 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._read(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._read(8))[0]
            payload = self._read(n)
            if b2 & 0x80:
                mask = payload[:4]; payload = bytes(x ^ mask[i % 4] for i, x in enumerate(payload[4:]))
            op = b1 & 0x0F
            if op == 9:
                self.s.sendall(bytes([0x8A, 0x80]) + os.urandom(4)); continue
            if op in (0, 1):
                parts.append(payload)
            if (b1 & 0x80) and parts:
                return json.loads(b"".join(parts))

    def call(self, method, **params):
        self.s.settimeout(60)
        self.id += 1
        self.s.sendall(self._frame(json.dumps({"id": self.id, "method": method, "params": params}).encode()))
        while True:
            m = self.recv()
            if m.get("id") == self.id:
                if "error" in m:
                    raise RuntimeError(m["error"])
                return m.get("result", {})
            self.events.append(m)

    def eval(self, expr, *args):
        expr = f"({expr.strip().rstrip(';')})({json.dumps(list(args), ensure_ascii=False)})"
        r = self.call("Runtime.evaluate", expression=expr, awaitPromise=True, returnByValue=True)
        if "exceptionDetails" in r:
            d = r["exceptionDetails"]
            return {"__js_error": (d.get("exception", {}).get("description") or d.get("text", ""))[:300]}
        return r.get("result", {}).get("value")

    def shot(self, path):
        r = self.call("Page.captureScreenshot", format="jpeg", quality=70)
        open(path, "wb").write(base64.b64decode(r["data"]))


class Browser:
    """一个独立的无头 Chrome：独立调试端口（系统分配）、独立缓存目录，关掉即删缓存目录。"""

    def __init__(self, origin, mobile=False):
        self.origin, self.mobile = origin, mobile
        self.prof = os.path.join(W, f'prof-{os.getpid()}-{random.randint(0, 9999)}')
        os.makedirs(self.prof, exist_ok=True)
        self.proc = subprocess.Popen([CHROME, "--headless=new", "--disable-gpu", "--remote-debugging-port=0",
                                      f"--user-data-dir={self.prof}", "--window-size=414,900", "--hide-scrollbars", "about:blank"],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        f = os.path.join(self.prof, 'DevToolsActivePort')
        for _ in range(120):
            try:
                port = open(f).read().split('\n')[0]
                if port:
                    break
            except Exception:
                pass
            time.sleep(0.25)
        else:
            self.close()
            sys.exit('Chrome 起不来（没有调试端口）')
        for _ in range(60):
            try:
                t = next(t for t in json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=2)) if t["type"] == "page")
                break
            except Exception:
                time.sleep(0.5)
        self.ws = WS(t["webSocketDebuggerUrl"])
        for m in ("Page.enable", "Runtime.enable", "Network.enable", "Log.enable", "Network.setCacheDisabled"):
            self.ws.call(m, **({"cacheDisabled": True} if m.endswith("setCacheDisabled") else {}))
        self.ws.call("Emulation.setDeviceMetricsOverride", width=414, height=900, deviceScaleFactor=1, mobile=False)
        if mobile:
            self.ws.call("Emulation.setTouchEmulationEnabled", enabled=True, maxTouchPoints=5)
            self.ws.call("Emulation.setUserAgentOverride", userAgent=MOBILE_UA)
        self.reqs, self.bodies, self.errors, self.problems, self.urls, self.pending_urls = {}, {}, [], [], {}, {}

    def close(self):
        try:
            self.proc.terminate()
        except Exception:
            pass
        shutil.rmtree(self.prof, ignore_errors=True)

    # ---- 事件 ----
    def _on(self, e):
        p = e.get("params", {})
        m = e.get("method")
        if m == "Network.requestWillBeSent":
            r = p["request"]
            self.urls[p["requestId"]] = r["url"]
            self.pending_urls[p["requestId"]] = r["url"]
            if PREFIX in r["url"]:
                self.reqs[p["requestId"]] = {"m": r["method"], "u": r["url"].split(PREFIX, 1)[1], "type": r.get("type")}
        elif m in ("Network.loadingFinished", "Network.loadingFailed"):
            self.pending_urls.pop(p["requestId"], None)
            if m == "Network.loadingFinished":
                return
        elif m == "Network.responseReceived" and p["requestId"] in self.reqs:
            self.reqs[p["requestId"]]["st"] = p["response"]["status"]
        elif m == "Network.loadingFinished" and p["requestId"] in self.reqs and self.reqs[p["requestId"]]["type"] in ("XHR", "Fetch"):
            try:
                j = json.loads(self.ws.call("Network.getResponseBody", requestId=p["requestId"]).get("body", ""))
                d = j.get("data")
                self.bodies[p["requestId"]] = {"state": j.get("state"), "code": j.get("code"),
                                               "n": len(d) if isinstance(d, (list, dict)) else None, "msg": (j.get("msg") or "")[:40]}
            except Exception:
                self.bodies[p["requestId"]] = {"state": "?"}
        elif m == "Runtime.exceptionThrown":
            d = p["exceptionDetails"]
            self.errors.append("JS " + (d.get("exception", {}).get("description") or d.get("text", ""))[:240].replace("\n", " "))
        elif m == "Runtime.consoleAPICalled" and p.get("type") in ("error", "warning"):
            self.problems.append("console." + p["type"] + ": " + " ".join(str(x.get("value") or x.get("description") or "")[:200] for x in p.get("args", [])))
        elif m == "Network.loadingFailed":
            if p.get("canceled"):
                return
            if p["requestId"] in self.reqs:
                self.reqs[p["requestId"]]["st"] = "X " + p.get("errorText", "")
            self.problems.append("FAILED: " + p.get("errorText", "") + " " + str(p.get("type")) + " " + self.urls.get(p["requestId"], "")[-70:])
        elif m == "Log.entryAdded" and p["entry"].get("level") == "error" and not p["entry"].get("url", "").endswith("favicon.ico"):
            self.problems.append("log: " + p["entry"].get("text", "")[:200] + " " + p["entry"].get("url", "")[-60:])

    def pump(self, seconds):
        end = time.time() + seconds
        while True:
            if self.ws.events:
                for x in self.ws.events:
                    self._on(x)
                self.ws.events.clear()
            left = end - time.time()
            if left <= 0:
                break
            self.ws.s.settimeout(left)
            try:
                self.ws.events.append(self.ws.recv())
            except (socket.timeout, TimeoutError):
                break
            except EOFError:
                sys.exit('浏览器连接断开')

    def js(self, body, *a):
        return self.ws.eval(("async (a) => {" if a else "async () => {") + JS_HELPERS + body + "}", *a)

    def route(self):
        return self.ws.eval("() => location.hash")

    def lines(self):
        return self.ws.eval("() => {" + JS_HELPERS + "return __lines(); }") or []

    def pending(self):
        return [rid for rid, r in self.reqs.items() if "st" not in r]

    def wait_api(self, rounds=12):
        for _ in range(rounds):
            if not self.pending():
                break
            self.pump(1)

    def sig(self, mark):
        out = []
        for rid, r in self.reqs.items():
            if float(rid.split(".")[0]) > mark:
                b = self.bodies.get(rid, {})
                q = r["u"].split("?")
                url = q[0] + ("?" + q[1][:90] if len(q) > 1 else "")
                out.append(f"{r['m']} {url} {r.get('st')} {b.get('state')} {b.get('code') or ''} {'' if b.get('n') is None else 'n=' + str(b.get('n'))} {b.get('msg') or ''}".strip())
        return sorted(out)

    # ---- 动作 ----
    def nav(self, path, wait=5, pretouch=False):
        if pretouch:
            # 页面加载前就开启触摸模拟，框架才会按"触摸设备"初始化下拉刷新
            self.ws.call("Emulation.setTouchEmulationEnabled", enabled=True, maxTouchPoints=1)
            self.ws.call("Emulation.setEmitTouchEventsForMouse", enabled=True, configuration="mobile")
        self.reqs.clear(); self.bodies.clear(); self.urls.clear(); self.pending_urls.clear(); del self.errors[:]; del self.problems[:]
        self.ws.call("Page.navigate", url=f"{self.origin}/index.html#{path}")
        self.pump(wait)
        # 页面组件加载失败时框架渲染 <div class="uni-async-error">连接服务器超时，点击屏幕重试</div>（两个版本都有，
        # 控制台与网络面板都没有报错）。重试点的是这个块本身，点 body 没用；点一次不好就整页重载。
        # 恢复后这个块可能还留在 DOM 里但不可见，所以只认可见的
        # 页面恢复后占位块还可能留着（有高度但页面内容已经在旁边），所以要看占位块所在那一页的正文里除占位文案外还有没有文字
        # （正文要取占位块自己那一页的：登录后会留着别的页，取第一个正文会误判）
        stuck = "(() => { const e = [...document.querySelectorAll('.uni-async-error')].find(x => x.getBoundingClientRect().height > 0); if (!e) return false; e.click(); return true; })()"
        for i in range(3):
            if not self.ws.eval(stuck):
                break
            if i == 1:
                self.ws.call("Page.reload")
            self.pump(5)
        if self.ws.eval("(() => { const e = [...document.querySelectorAll('.uni-async-error')].find(x => x.getBoundingClientRect().height > 0); if (!e) return false; return !(e.closest('uni-page-body') || document.body).innerText.replace(/连接服务器超时|点击屏幕重试/g, '').trim(); })()"):
            print('  ? 正文为空且留着加载失败占位块（需看截图确认）:', path, '控制台:', ' | '.join(dict.fromkeys(self.problems))[:400], flush=True)
        self.wait_api()
        self.pump(0.5)

    def gesture(self, kind, x, y0, y1, twait=2.5):
        if kind == "touch":
            self.ws.call("Emulation.setTouchEmulationEnabled", enabled=True, maxTouchPoints=1)
            self.ws.call("Input.dispatchTouchEvent", type="touchStart", touchPoints=[{"x": x, "y": y0}])
            for i in range(1, 31):
                self.pump(0.03)
                self.ws.call("Input.dispatchTouchEvent", type="touchMove", touchPoints=[{"x": x, "y": y0 + (y1 - y0) * i / 30}])
            self.pump(0.4)
            self.ws.call("Input.dispatchTouchEvent", type="touchEnd", touchPoints=[])
        else:
            self.ws.call("Input.dispatchMouseEvent", type="mousePressed", x=x, y=y0, button="left", clickCount=1)
            for i in range(1, 31):
                self.pump(0.03)
                self.ws.call("Input.dispatchMouseEvent", type="mouseMoved", x=x, y=y0 + (y1 - y0) * i / 30, button="left")
            self.pump(0.4)
            self.ws.call("Input.dispatchMouseEvent", type="mouseReleased", x=x, y=y1, button="left", clickCount=1)
        self.pump(twait)

    def login(self, user, pw):
        self.nav("/pages/login/index", 6)
        r = self.js("""const sleep = ms => new Promise(r => setTimeout(r, ms)); let ins = []; for (let i = 0; i < 60 && ins.length < 2; i++) { await sleep(250); ins = [...document.querySelectorAll('input')].filter(__vis); } if (ins.length < 2) return 'no inputs '+ ins.length;
            const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set; set.call(ins[0], a[0]); ins[0].dispatchEvent(new Event('input', {bubbles: true})); await sleep(200);
            set.call(ins[1], a[1]); ins[1].dispatchEvent(new Event('input', {bubbles: true})); await sleep(300); (document.querySelector('.login-btn uni-button') || document.querySelector('.login-btn')).click(); return 'ok';""", user, pw)
        if r != "ok":
            # 两个浏览器同时冷启动时首个页面可能还没渲染出来：重开一次登录页
            self.nav("/pages/login/index", 8)
            r = self.js("""const sleep = ms => new Promise(r => setTimeout(r, ms)); let ins = []; for (let i = 0; i < 60 && ins.length < 2; i++) { await sleep(250); ins = [...document.querySelectorAll('input')].filter(__vis); } if (ins.length < 2) return 'no inputs '+ ins.length;
                const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set; set.call(ins[0], a[0]); ins[0].dispatchEvent(new Event('input', {bubbles: true})); await sleep(200);
                set.call(ins[1], a[1]); ins[1].dispatchEvent(new Event('input', {bubbles: true})); await sleep(300); (document.querySelector('.login-btn uni-button') || document.querySelector('.login-btn')).click(); return 'ok';""", user, pw)
        if r != "ok":
            self.ws.shot(f'{outdir("log")}/fail-{self.origin.rsplit(chr(58), 1)[-1]}.jpg')
            sys.exit(f'登录页填不上账号密码: {r}；页面文本: ' + ' / '.join((self.lines() or ['(空)'])[:8])[:200] + '；加载问题: ' + ' | '.join(dict.fromkeys(self.problems))[:600] + '；JS 报错: ' + ' | '.join(self.errors)[:500] + '；未完成的请求: ' + ' '.join(u[-60:] for u in list(self.pending_urls.values())[:10]))
        for _ in range(20):
            self.pump(1)
            st = self.js("""const lf = __leafs(); const tip = lf.find(e => /强制登录|已在.*登录/.test(e.textContent || '')); const btn = tip && lf.find(e => e !== tip && /^(确定|确认|强制登录)$/.test((e.textContent || '').trim())); if (btn) { btn.click(); return 'modal'; } return location.hash;""")
            if not str(st).startswith("#/pages/login"):
                break
        # 登录成功后首页还要拉菜单与用户信息：等到首页内容出来再继续，超时页则点屏幕重试
        for _ in range(40):
            self.pump(1)
            st = self.js("const L = __leafs(); const to = L.find(e => /连接服务器超时/.test(e.textContent)); if (to) { document.body.click(); return 'retry'; } return L.some(e => /%s/.test(e.textContent)) ? 'ready' : 'wait ' + location.hash;" % READY)
            if st == "ready":
                break
        self.pump(2)
        if str(self.route()).startswith("#/pages/login"):
            sys.exit(f'登录失败，仍停在 {self.route()}')
        return self.route()


def read_pw(k):
    try:
        return open(pwfile(k)).read().strip()
    except Exception:
        sys.exit(f'读不到密码文件 {pwfile(k)}（或设 {k}PWFILE）')


def load_pages(f):
    return [p if isinstance(p, str) else p.get('path') for p in json.load(open(f, encoding='utf8'))]


def pick(pages, idx):
    return sorted(int(x) for x in idx.split(',')) if idx else list(range(len(pages)))


def watchdog():
    def h(*_):
        sys.exit(f'超过总超时 {TIMEOUT}s，退出')
    signal.signal(signal.SIGALRM, h)
    signal.alarm(TIMEOUT)


def open_side(k, mobile, need_pw=True):
    if os.environ.get('E2E_NOLOGIN'):
        need_pw = False          # 游客端等没有可用测试账号时：不登录，只看公开页面
    o, u = side(k)
    b = Browser(o, mobile)
    try:
        r = b.login(u, read_pw(k)) if need_pw else b.nav('/', 6)
    except BaseException:
        b.close()        # 登录失败也要关浏览器，否则无头 Chrome 越积越多，后面的页面加载全部超时
        raise
    print(f'[{k}] login -> {r}', flush=True)
    return b


def run_parallel(cmd, common, sides, tags=None):
    """同一个子命令在 X/B 各起一个进程并行跑；日志落 out/<tags[k]>.log，每 15 秒报一次进度。"""
    procs = {}
    for k in sides:
        log = f'{outdir("log")}/{cmd}-{(tags or {}).get(k, k)}.log'      # 各子进程的完整输出
        lf = open(log, 'w', encoding='utf8') if log else subprocess.DEVNULL
        procs[k] = (subprocess.Popen([sys.executable, __file__, cmd, *common[:SIDE_AT[cmd]], k, *common[SIDE_AT[cmd]:]], stdout=lf, stderr=subprocess.STDOUT), lf, log, time.time())
    while True:
        run = [(k, t) for k, (p, _, _, t) in procs.items() if p.poll() is None]
        if not run:
            break
        time.sleep(15)
        run = [(k, t) for k, (p, _, _, t) in procs.items() if p.poll() is None]
        if run:
            print('  运行中: ' + '  '.join(f'{k} {int(time.time() - t)}s' for k, t in run), flush=True)
    bad = []
    for k, (p, lf, log, _) in procs.items():
        lf.close()
        if p.returncode:
            bad.append(k)
            print(f'[{k}] 退出码 {p.returncode}，日志末尾:', flush=True)
            print(''.join(open(log, encoding='utf8').readlines()[-12:]), flush=True)
    return bad


# ============ scenario ============
def cmd_scenario(a):
    """步骤是对象数组，每个对象的键:
    nav      页面路径（不带 #）；wait 等待秒数（默认 5）；pretouch=true 导航前开启触摸模拟
    js       页面里执行的 JS 函数体（可 return，数组/对象原样返回）；args 传给 a[0..] 的参数
    name     打印时的标签；max      打印截断长度（默认 1500；大结果设 400000）
    shot     截图保存名（不带 .jpg）
    touch    [x, y0, y1] 真实触摸滑动；drag [x, y0, y1] 鼠标拖动；twait 手势后等待秒数（默认 2.5）
    占位符: {K} → 甲/乙（按 side），{PW} → 该账号的密码
    页面里可用的辅助函数: __vis __leafs __lines __clickable __cands __ct(文本) __find(key)"""
    f, k = a[0], a[1]
    mobile = '--mobile' in a
    shots = a[a.index('--shots') + 1] if '--shots' in a else None
    watchdog()
    steps = json.loads(json.dumps(json.load(open(f, encoding='utf8')), ensure_ascii=False).replace('{K}', '甲' if k == 'X' else '乙'))
    if any('{PW}' in json.dumps(s) for s in steps):
        steps = json.loads(json.dumps(steps, ensure_ascii=False).replace('{PW}', read_pw(k)))
    b = open_side(k, mobile, need_pw=True)
    try:
        for st in steps:
            if st.get("nav"):
                b.nav(st["nav"], st.get("wait", 5), st.get("pretouch", False))
            if st.get("touch"):
                b.gesture("touch", *st["touch"], twait=st.get("twait", 2.5))
            if st.get("drag"):
                b.gesture("drag", *st["drag"], twait=st.get("twait", 2.5))
            if st.get("js"):
                r = b.js(st["js"], *st.get("args", []))
                print(st.get("name", "step"), "=>", json.dumps(r, ensure_ascii=False)[:int(st.get("max", 1500))], flush=True)
                if st.get("wait") is None:
                    b.pump(1.5)
            if st.get("wait") and not st.get("js"):
                b.pump(st["wait"])
            if st.get("shot"):
                d = shots or os.path.join(outdir('shots'), k)
                os.makedirs(d, exist_ok=True)
                b.ws.shot(os.path.join(d, st["shot"] + ".jpg"))
    finally:
        seen = []
        for x in b.problems:
            if x not in seen:
                seen.append(x)
        print('problems:', ' || '.join(s[:260] for s in seen[:25]) or '无', flush=True)
        b.close()


def cmd_pair(a):
    f, tag = a[0], a[1]
    mobile = '--mobile' in a
    sides = [s for s in a[2:] if s in SIDES] or list(SIDES)
    od = outdir(tag)
    bad = run_parallel('scenario', [f], sides, {k: k for k in sides})
    # 子进程不带 --shots，截图落在 out/shots/<side>；挪到本次 tag 的目录下
    for k in sides:
        src = os.path.join(W, 'out', 'shots', k)
        if os.path.isdir(src):
            shutil.rmtree(f'{od}/{k}', ignore_errors=True)
            os.replace(src, f'{od}/{k}')
    if bad:
        print('失败:', bad)
        return 1
    if len(sides) < 2:
        print(f'完成，截图在 {od}/{sides[0]}')
        return 0
    from PIL import Image, ImageChops
    pd = outdir(f'{tag}/pairs')
    for fn in sorted(os.listdir(f'{od}/X')):
        if not fn.endswith('.jpg') or not os.path.exists(f'{od}/B/{fn}'):
            print('基线没有对应截图', fn)
            continue
        ia, ib = Image.open(f'{od}/X/{fn}').convert('RGB'), Image.open(f'{od}/B/{fn}').convert('RGB')
        m = Image.new('RGB', (ia.width + ib.width + 6, max(ia.height, ib.height)), 'red')
        m.paste(ia, (0, 0)); m.paste(ib, (ia.width + 6, 0)); m.save(f'{pd}/{fn}')
        diff = ImageChops.difference(ia.crop((0, 0, 412, 845)), ib.crop((2, 0, 414, 845))).convert('L').point(lambda v: 255 if v > 48 else 0)
        print(f'{fn:28s} diff={sum(diff.histogram()[255:]) / (412 * 845) * 100:5.1f}%')
    print(f'左右对照图在 {pd}（左 X 右 B）')
    return 0


# ============ sweep ============
def cmd_sweep(a):
    pages, first, last, k = load_pages(a[0]), int(a[1]), int(a[2]), a[3]
    watchdog()
    od = os.path.join(outdir('sweep'), k)
    sd = os.path.join(od, 'shots'); os.makedirs(sd, exist_ok=True)
    o, u = side(k)
    b = open_side(k, False)
    pat = re.compile(r"搜索|确定|确认|新增|保存|提交|查询|搜索|查找|重置|登录|Search", re.I)
    try:
        for idx in range(first, min(last, len(pages) - 1) + 1):
            path = pages[idx]
            res = {"page": path, "load": {}, "clicks": [], "filled_clicks": []}
            t0 = time.time()
            b.nav(path, wait=2)
            res["load"] = {"route": b.route(), "reqs": b.sig(0), "errors": list(b.errors)}
            b.ws.shot(f"{sd}/{idx:02d}_load.jpg")

            def sweep(store, only=None):
                for key in (b.js("() => {" + JS_HELPERS + "return __cands().map(x => x[0]); }") or []):
                    if only and not only(key):
                        continue
                    if b.route() != "#" + path:
                        b.nav(path, wait=2)
                    before = b.lines(); mark = max((float(r.split(".")[0]) for r in b.reqs), default=0); del b.errors[:]
                    ok = b.js("const e = __find(a[0]); if (!e) return 'lost'; e.scrollIntoView({block: 'center'}); e.click(); return 'ok';", key)
                    b.pump(3); b.wait_api(8); b.pump(0.5)
                    after = b.lines()
                    new = [x for x in after if x not in set(before)][:10]
                    rec = {"key": key, "click": ok, "route": b.route(), "reqs": b.sig(mark), "new": [x[:50] for x in new],
                           "gone": len([x for x in before if x not in set(after)]), "errors": list(b.errors)}
                    store.append(rec)
                    b.ws.shot(f"{sd}/{idx:02d}_{len(store) - 1:02d}.jpg")
                    # 路由没变但弹了东西：先试着关掉（取消/关闭），关不掉就按 ESC
                    if rec["route"] == "#" + path and new:
                        closed = b.js("""const lf = __leafs(); const c = lf.find(e => /^(取消|关闭|Cancel|Close|返回)$/.test((e.textContent||'').trim()) && new Set(a[0]).has(e.textContent.trim()));
                            if (c) { c.click(); return 'cancel'; } return 'none';""", new)
                        b.pump(1.2)
                        if closed == "none":
                            for t in ("keyDown", "keyUp"):
                                b.ws.call("Input.dispatchKeyEvent", type=t, key="Escape", code="Escape", windowsVirtualKeyCode=27)
                            b.pump(1.0)
                    if rec["route"] != "#" + path and rec["route"].startswith("#/pages/login"):
                        print("  !! 被踢回登录页（多半是账号权限不全，接口 403）", key, flush=True)
                        b.login(u, read_pw(k)); b.nav(path, wait=2)

            sweep(res["clicks"])
            # 填表后再点一遍操作类按钮
            res["filled_inputs"] = b.js("""
                const sleep = ms => new Promise(r => setTimeout(r, ms));
                const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
                const ins = [...document.querySelectorAll('input')].filter(e => __vis(e) && !/radio|checkbox|file/.test(e.type));
                ins.forEach((e, i) => { set.call(e, a[0] + i); e.dispatchEvent(new Event('input', {bubbles: true})); });
                await sleep(300);
                const ta = [...document.querySelectorAll('textarea')].filter(__vis); ta.forEach(e => { e.value = a[0]; e.dispatchEvent(new Event('input', {bubbles: true})); });
                return ins.length + ta.length;
            """, os.environ.get('E2E_MARKER', 'x8e2e'))
            if b.route() != "#" + path:
                b.nav(path, wait=2)
            sweep(res["filled_clicks"], only=lambda key: bool(pat.search(key)))
            res["seconds"] = round(time.time() - t0)
            json.dump(res, open(f"{od}/result-{idx:02d}.json", "w"), ensure_ascii=False, indent=1)
            print(f"[{idx:02d}] {path} clicks={len(res['clicks'])} filled={len(res['filled_clicks'])} {res['seconds']}s "
                  f"err={len(res['load']['errors'])}+{sum(len(c['errors']) for c in res['clicks'])}", flush=True)
    finally:
        b.close()


VOL = re.compile(r"\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(\.\d+)?|\d{2}:\d{2}:\d{2}|\d{4,}")


def cmd_sweepcmp(a):
    d = outdir('sweep')
    norm_key = lambda k: re.sub(r"^(UNI-)", "", k.upper()).replace("UNI-", "")
    norm_req = lambda r: re.sub(r"[?&](_t|t|timestamp|_=)\d+", "", r)
    vol = lambda ls: [VOL.sub("#", x) for x in ls]
    idxs = [int(x) for x in a if x.isdigit()] or sorted(int(f[7:9]) for f in os.listdir(f'{d}/X') if f.startswith("result-") and os.path.exists(f'{d}/B/{f}'))
    tot = 0
    for i in idxs:
        f = f"result-{i:02d}.json"
        x, b = json.load(open(f"{d}/X/{f}")), json.load(open(f"{d}/B/{f}"))
        print(f"\n=== [{i:02d}] {x['page']}")
        out = []
        if x["load"]["route"] != b["load"]["route"]:
            out.append(f"  LOAD route  X={x['load']['route']}  B={b['load']['route']}")
        if sorted(map(norm_req, x["load"]["reqs"])) != sorted(map(norm_req, b["load"]["reqs"])):
            out.append("  LOAD reqs differ:\n" + "\n".join("    " + l for l in difflib.unified_diff(sorted(map(norm_req, b["load"]["reqs"])), sorted(map(norm_req, x["load"]["reqs"])), "B", "X", lineterm="", n=0)))
        ex = [e.split("\n")[0] for e in x["load"]["errors"]]; eb = [e.split("\n")[0] for e in b["load"]["errors"]]
        if sorted(ex) != sorted(eb):
            out.append(f"  LOAD errors  X={ex[:3]}  B={eb[:3]}")
        for sec in ("clicks", "filled_clicks"):
            kx = [(norm_key(c["key"]), c) for c in x[sec]]; kb = [(norm_key(c["key"]), c) for c in b[sec]]
            if [k for k, _ in kx] != [k for k, _ in kb]:
                out.append(f"  {sec} 候选不同: X={len(kx)} B={len(kb)}")
                out.append("\n".join("    " + l for l in difflib.unified_diff([k for k, _ in kb], [k for k, _ in kx], "B", "X", lineterm="", n=0)))
            kbmap = {}
            for key, c in kb:
                kbmap.setdefault(key, []).append(c)
            for key, cx in kx:
                lst = kbmap.get(key)
                if not lst:
                    continue
                cb = lst.pop(0)
                dlt = []
                if cx["route"] != cb["route"]:
                    dlt.append(f"route X={cx['route']} B={cb['route']}")
                rx, rb = sorted(map(norm_req, cx["reqs"])), sorted(map(norm_req, cb["reqs"]))
                if rx != rb:
                    dlt.append("reqs:\n" + "\n".join("      " + l for l in difflib.unified_diff(rb, rx, "B", "X", lineterm="", n=0)))
                if set(vol(cx["new"])) != set(vol(cb["new"])):
                    dlt.append("new text:\n" + "\n".join("      " + l for l in difflib.unified_diff(vol(cb["new"]), vol(cx["new"]), "B", "X", lineterm="", n=0)))
                if sorted(e.split("\n")[0] for e in cx["errors"]) != sorted(e.split("\n")[0] for e in cb["errors"]):
                    dlt.append(f"errors X={[e.split(chr(10))[0][:120] for e in cx['errors']][:2]} B={[e.split(chr(10))[0][:120] for e in cb['errors']][:2]}")
                if dlt:
                    out.append(f"  [{sec[0]}] {key[:90]}\n      " + "\n      ".join(dlt))
        tot += len(out)
        for l in out[:int(os.environ.get("MAXL", "60"))]:
            print(l[:400])
    print("\nTOTAL diff lines:", tot)


# ============ geo ============
def geo_name(mobile, sub):
    return ("geom" if mobile else "geo") + ("-sub" if sub else "")


def cmd_geo(a):
    pages, k = load_pages(a[0]), a[1]
    idx = a[2] if len(a) > 2 and not a[2].startswith('--') else None
    mobile = '--mobile' in a
    watchdog()
    b = open_side(k, mobile)
    out = {}
    try:
        for i in pick(pages, idx):
            t0 = time.time()
            b.nav(pages[i], 8)
            out[i] = b.js(GEO_JS) or []
            print(f'[{k}] {i:02d} {pages[i]} {len(out[i])} 块 {int(time.time() - t0)}s', flush=True)
    finally:
        b.close()
    json.dump(out, open(f'{outdir(geo_name(mobile, idx))}/{k}.json', 'w', encoding='utf8'), ensure_ascii=False)


def cmd_geocmp(a):
    mobile = '--mobile' in a
    files = [x for x in a if not x.startswith('--')]
    d = outdir(geo_name(mobile, True) if '--sub' in a else geo_name(mobile, False))
    pages = load_pages(files[0]) if files else []
    if not all(os.path.exists(f'{d}/{k}.json') for k in SIDES):
        sys.exit(f'没有量取结果，先跑 geo（{d}/X.json、B.json）')
    X = {int(i): v for i, v in json.load(open(f'{d}/X.json', encoding='utf8')).items()}
    B = {int(i): v for i, v in json.load(open(f'{d}/B.json', encoding='utf8')).items()}
    ok = lambda r: isinstance(r, list) and len(r) == 7
    nod = lambda t: not any(ch.isdigit() for ch in t)      # 带数字的文本多是实时数据，缺了不算差异
    tot = valid = 0
    for i in sorted(X):
        xb = {r[0]: r for r in X[i] if ok(r)}
        bb = {r[0]: r for r in B.get(i, []) if ok(r)}
        diff = [(t, r, bb[t]) for t, r in xb.items() if t in bb
                and (abs(r[1] - bb[t][1]) > 1.6 or abs(r[2] - bb[t][2]) > 1.6 or abs(r[3] - bb[t][3]) > 1.6
                     or r[4] != bb[t][4] or r[5] != bb[t][5])]
        ox = [t for t in xb if t not in bb and nod(t)]
        ob = [t for t in bb if t not in xb and nod(t)]
        bad = sum(1 for r in X[i] + B.get(i, []) if not ok(r))
        if len(xb) >= 5 and len(bb) >= 5:
            valid += 1
        tot += len(diff)
        if diff or ox or ob or bad or len(xb) < 5 or len(bb) < 5:
            print(f'{i:02d} {pages[i] if i < len(pages) else ""}：文本 X{len(xb)} B{len(bb)} 异常条目 {bad} 位置/尺寸/字号差异 {len(diff)} 仅X {len(ox)} 仅B {len(ob)}')
            for t, r, s in diff[:8]:
                print('    ', t, 'X=', r[1:], 'B=', s[1:])
            if ox[:4]:
                print('     仅X:', ox[:4])
            if ob[:4]:
                print('     仅B:', ob[:4])
    print(f'{"手机" if mobile else "桌面"}口径: 有效页 {valid}/{len(X)}，总差异 {tot}')
    return 0 if tot == 0 and valid == len(X) == len(B) else 1


def cmd_recheck(a):
    """只重量指定页：改完代码别整轮回归，只测受影响的页。"""
    pages, idx = a[0], a[1]
    rest = ['--mobile'] if '--mobile' in a else []
    if run_parallel('geo', [pages, idx, *rest], list(SIDES)):
        return 1
    return cmd_geocmp([pages, '--sub', *rest])


# ============ ovf ============
def cmd_ovf(a):
    pages, k = load_pages(a[0]), a[1]
    idx = a[2] if len(a) > 2 and not a[2].startswith('--') else None
    watchdog()
    b = open_side(k, False)
    out = {}
    try:
        for i in pick(pages, idx):
            t0 = time.time()
            b.nav(pages[i], 8)
            out[i] = [str(x) for x in (b.js(OVF_JS) or [])]
            print(f'[{k}] {i:02d} {pages[i]} 溢出 {len(out[i])} {int(time.time() - t0)}s', flush=True)
    finally:
        b.close()
    json.dump(out, open(f'{outdir("ovf")}/{k}.json', 'w', encoding='utf8'), ensure_ascii=False)


def cmd_ovfcmp(a):
    d = outdir('ovf')
    pages = load_pages(a[0]) if a and not a[0].startswith('--') else []
    X = {int(i): v for i, v in json.load(open(f'{d}/X.json', encoding='utf8')).items()}
    B = {int(i): v for i, v in json.load(open(f'{d}/B.json', encoding='utf8')).items()}
    key = lambda r: re.sub(r'\d', '#', r.split(' ')[0])     # 文本里的数字换成 #，实时数据不影响比对
    tot = 0
    for i in sorted(X):
        bt = {key(r) for r in B.get(i, [])}
        xo = [r for r in X[i] if key(r) not in bt]
        bo = [r for r in B.get(i, []) if key(r) not in {key(r) for r in X[i]}]
        tot += len(xo) + len(bo)
        if xo or bo:
            print(f'== {i:02d} {pages[i] if i < len(pages) else ""} X溢出{len(X[i])} B溢出{len(B.get(i, []))} 仅X {len(xo)} 仅B {len(bo)}')
            for r in xo[:12]:
                print('    X+', r[:110])
            for r in bo[:8]:
                print('    B+', r[:110])
    print(f'溢出: 页 X {len(X)} B {len(B)} | 块 X {sum(map(len, X.values()))} B {sum(map(len, B.values()))} | 两版不一致 {tot}')
    return 0 if tot == 0 else 1


# ============ shots ============
def cmd_shots(a):
    pages, k = load_pages(a[0]), a[1]
    idx = a[2] if len(a) > 2 and not a[2].startswith('--') else None
    mobile = '--mobile' in a
    watchdog()
    d = os.path.join(outdir('px-m' if mobile else 'px'), k)
    os.makedirs(d, exist_ok=True)
    b = open_side(k, mobile)
    try:
        for i in pick(pages, idx):
            b.nav(pages[i], 7)
            b.ws.shot(f'{d}/{i:02d}.jpg')
            print(f'[{k}] {i:02d} {pages[i]}', flush=True)
    finally:
        b.close()


def cmd_shotcmp(a):
    from PIL import Image, ImageChops
    mobile = '--mobile' in a
    base = outdir('px-m' if mobile else 'px')
    cd = outdir(('px-m' if mobile else 'px') + '/cmp')
    pages = load_pages(a[0]) if a and not a[0].startswith('--') else []
    tot = n = 0
    for fn in sorted(os.listdir(f'{base}/X')):
        if not fn.endswith('.jpg') or not os.path.exists(f'{base}/B/{fn}'):
            print('基线没有对应截图', fn)
            continue
        i = int(fn[:2])
        ia = Image.open(f'{base}/X/{fn}').convert('RGB')
        ib = Image.open(f'{base}/B/{fn}').convert('RGB')
        if ib.width >= 416:               # 基线截图右侧有 2px 滚动条留白，对齐后再比
            ib = ib.crop((2, 0, 416, 900))
        diff = ImageChops.difference(ia, ib).convert('L').point(lambda v: 255 if v > 48 else 0)
        pct = diff.histogram()[255] / (ia.width * ia.height) * 100
        n += 1
        tot += pct > 1
        m = Image.new('RGB', (ia.width * 3 + 12, ia.height), 'red')
        m.paste(ia, (0, 0)); m.paste(ib, (ia.width + 6, 0)); m.paste(Image.merge('RGB', (diff, diff, diff)), (ia.width * 2 + 12, 0))
        m.save(f'{cd}/{fn}')
        print(f'{i:02d} {pct:5.1f}% {str(diff.getbbox()):22s} {pages[i] if i < len(pages) else ""}')
    print(f'{"手机" if mobile else "桌面"}口径: {n} 页，差异比例超过 1% 的 {tot} 页（对照图 {cd}：左 X 中 B 右 差异）')
    return 0 if tot == 0 else 1


# 每个可见文字块的祖先链（自元素往上 12 层），每层一个数组，下标含义见 PROPS
WHY_JS = r"""
const out = {}; const seen = new Map();
for (const e of document.querySelectorAll('body *')) {
  if (e.children.length) continue;
  const t = (e.textContent||'').trim(); if (!t) continue;
  const b = e.getBoundingClientRect(); if (b.width < 1 || b.height < 1 || b.top >= 900 || (e.checkVisibility && !e.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true }))) continue;
  const k0 = t.slice(0, 40); const key = k0 + '#' + (seen.get(k0) || 0); seen.set(k0, (seen.get(k0) || 0) + 1);
  const chain = []; let p = e;
  for (let i = 0; p && i < 12; i++, p = p.parentElement) { const c = getComputedStyle(p), r = p.getBoundingClientRect(); chain.push([p.tagName.replace('UNI-','') + '.' + String(p.className).slice(0, 44), c.display, c.flexDirection, c.flexWrap, c.justifyContent, c.alignItems, c.textAlign, Math.round(r.width * 10) / 10, Math.round(r.height * 10) / 10, Math.round(r.top * 10) / 10, c.paddingTop, c.marginTop, c.flexShrink, c.position, c.fontSize, c.lineHeight, c.height, c.flexGrow, c.flexBasis, c.whiteSpace, c.width]); }
  out[key] = chain;
}
return out;
"""


# 祖先链每层的属性下标 → 名字。w/h/top 是量出来的位置，其余是计算样式
PROPS = ((1, 'display'), (2, 'dir'), (3, 'wrap'), (4, 'justify'), (5, 'align'), (6, 'textAlign'), (7, 'w'), (8, 'h'), (9, 'top'),
         (10, 'padT'), (11, 'marT'), (12, 'shrink'), (13, 'pos'), (14, 'fs'), (15, 'lh'), (16, 'h'), (17, 'grow'), (18, 'basis'),
         (19, 'ws'), (20, 'w'))
# 两版取值不同、但排布效果相同的属性值（相对定位≡静态、view 默认不收缩、left≡start、主轴起点≡normal、交叉轴拉伸≡normal），不算命中
INTRINSIC = {'shrink': {('0', '1')}, 'pos': {('relative', 'static')}, 'textAlign': {('left', 'start')},
             'justify': {('flex-start', 'normal')}, 'align': {('stretch', 'normal')}}


def collect_results():
    """读两版 scenario 日志里的"<名字> => <返回值>"行，返回 {(版, 页号或名字): 返回值}。名字以 @ 开头时是页号。"""
    res = {}
    for k in SIDES:
        for l in open(f'{outdir("log")}/scenario-{k}.log', encoding='utf8'):
            if ' => ' in l and not l.startswith('['):
                name, v = l.split(' => ', 1)
                v = json.loads(v)
                res[(k, int(name[1:]) if name[0] == '@' else name)] = json.loads(v) if isinstance(v, str) else v
    return res


def run_steps(f, steps, mobile=False):
    """步骤写进 f、交给两版的 scenario 各跑一遍，返回 collect_results()；有一版跑失败返回 None。"""
    json.dump(steps, open(f, 'w', encoding='utf8'), ensure_ascii=False)
    if run_parallel('scenario', [f, *(['--mobile'] if mobile else [])], list(SIDES)):
        return None
    return collect_results()


def cmd_why(a):
    """两版按文字块对齐祖先链，把"哪一级容器的什么属性不同"归类计数。用法: why <pages.json> <页号,页号> [--mobile] [--reuse 只重新归类，不重新采集]"""
    pages, idx = load_pages(a[0]), (a[1] if len(a) > 1 and not a[1].startswith('--') else None)
    mobile = '--mobile' in a
    f = f'{outdir("why")}/steps.json'
    steps = [st for i in pick(pages, idx) for st in ({"nav": pages[i], "wait": 8}, {"name": f"@{i}", "js": WHY_JS, "max": 4000000})]
    if '--reuse' in a:
        res = collect_results()
    else:
        res = run_steps(f, steps, mobile)
        if res is None:
            return 1
    for i in pick(pages, idx):
        X, B = res.get(('X', i), {}), res.get(('B', i), {})
        bucket = {}
        for key, xc in X.items():
            bc = B.get(key)
            if not bc or len(xc) != len(bc):
                continue
            if abs(xc[0][8] - bc[0][8]) <= 1.6 and abs(xc[0][9] - bc[0][9]) <= 1.6 and xc[0][7] == bc[0][7]:
                continue
            # 自下往上找第一处"排布相关属性"不同的祖先；尺寸不同但属性都相同的，记到最近的一级
            # 运行时固有差异（相对定位≡静态、view 默认不收缩、left≡start、主轴起点≡normal、交叉轴拉伸≡normal）不算命中
            names = dict(PROPS)
            eq = lambda j, xv, bv: (xv, bv) in INTRINSIC.get(names[j], ()) or (bv, xv) in INTRINSIC.get(names[j], ())
            hit = None
            for d, (x, b) in enumerate(zip(xc[1:7], bc[1:7]), 1):
                # 量出来的 w/top 不算"排布属性"，属性都相同只是尺寸不同的记到最近的一级
                diff = [f"{names[j]}:{x[j]}→{b[j]}" for j in names if j not in (7, 9) and x[j] != b[j] and not eq(j, x[j], b[j])]
                if diff:
                    hit = (d, x[0], ' '.join(diff), x[0] == bc[d][0])
                    break
            if not hit:
                hit = (1, xc[0][0] if len(xc) > 1 else 'leaf', '仅尺寸/位置不同', True)
            name = f"↑{hit[0]} {hit[1]}  [{hit[2]}]" + ('' if hit[3] else '  (两版类名不同)')
            bucket.setdefault(name, []).append(key)
        print(f'== {i:02d} {pages[i]}：差异文本 {sum(map(len, bucket.values()))}，归为 {len(bucket)} 类')
        for name, keys in sorted(bucket.items(), key=lambda kv: -len(kv[1]))[:int(os.environ.get('MAXB', '14'))]:
            print(f'   {len(keys):3d}  {name[:230]}')
            if os.environ.get('SHOWKEYS'):
                print('        ', keys[:5])
    return 0


# ============ chain ============
def cmd_chain(a):
    nav, text = a[0], a[1]
    f = f'{outdir("chain")}/steps.json'
    res = run_steps(f, [{"nav": nav, "wait": 8}, {"name": "chain", "js": "const TXT=" + json.dumps(text) + ";" + CHAIN_JS, "max": 20000}])
    if res is None:
        return 1
    for k in SIDES:
        v = res.get((k, 'chain'))
        print(f'[{k}]', '没找到这段文字' if not v else '')
        for e in (v or []):
            print('   ' + '\n   '.join(e))



# ============ mbmt ============
def cmd_mbmt(a):
    """uni-app 里相邻的 mb 与 mt 折叠，uni-app x 的 view 是 flex 容器不折叠。"""
    hits = {}
    for base in a:
        for root, _, fs in os.walk(base):
            if any(x in root for x in ('node_modules', 'unpackage', os.sep + '.git')):
                continue
            for n in fs:
                if not n.endswith(('.uvue', '.vue')):
                    continue
                f = os.path.join(root, n)
                L = open(f, encoding='utf8').read().split('\n')
                for i, l in enumerate(L):
                    m = re.search(r'<view class="([^"]*)"', l)
                    if not m or not re.search(r'["\s]mt-\[', m.group(1)) or 'flex' in m.group(1):
                        continue
                    j = i - 1
                    while j >= 0 and not L[j].strip():
                        j -= 1
                    if L[j].strip() != '</view>':
                        continue
                    k = j
                    while k >= 0 and not re.search(r'<view ', L[k]):
                        k -= 1
                    if k >= 0 and re.search(r'["\s]mb-\[', L[k]):
                        hits.setdefault(f, []).append(i + 1)
    for f, v in hits.items():
        print(f, v)
    print(f'共 {len(hits)} 个文件')
    return 0 if not hits else 1


# ============ 入口 ============
SIDE_AT = {'scenario': 1, 'geo': 1, 'ovf': 1, 'shots': 1, 'sweep': 3}
NOARG = {'sweepcmp': cmd_sweepcmp, 'geocmp': cmd_geocmp, 'ovfcmp': cmd_ovfcmp, 'shotcmp': cmd_shotcmp}

if __name__ == '__main__':
    os.makedirs(W, exist_ok=True)
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    cmd, a = sys.argv[1], sys.argv[2:]
    if cmd == 'mbmt':
        sys.exit(cmd_mbmt(a))
    if cmd == 'recheck':
        sys.exit(cmd_recheck(a))
    if cmd == 'pair':
        sys.exit(cmd_pair(a))
    if cmd == 'why':
        sys.exit(cmd_why(a))
    if cmd == 'chain':
        cmd_chain(a)
        sys.exit(0)
    pos = SIDE_AT.get(cmd)
    if pos is not None and len(a) > pos and a[pos] == 'XB':
        sys.exit(1 if run_parallel(cmd, a[:pos] + a[pos + 1:], list(SIDES)) else 0)
    fn = {'scenario': cmd_scenario, 'geo': cmd_geo, 'ovf': cmd_ovf, 'shots': cmd_shots, 'sweep': cmd_sweep}.get(cmd)
    if fn:
        fn(a)
        sys.exit(0)
    if cmd in NOARG:
        sys.exit(NOARG[cmd](a))
    sys.exit(__doc__)
