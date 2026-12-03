# -*- coding: utf-8 -*-
"""
从花瓣网 (huaban.com) 个人主页 / 画板批量下载高清图片。

核心难点：花瓣用腾讯 EdgeOne 拦截自动化浏览器，且图片 CDN 的 auth_key 与
尺寸档位绑定。本脚本以「非自动化」方式启动真实浏览器并连接 CDP，绕过拦截，
再从每个 pin 详情页取官方 fw1200 高清链接下载。

两种模式:
  A. 关键词搜索（推荐，用于找符合设计场景的参考图）:
     python huaban_scrape.py --search "保湿精华,成分页" --scene skincare-detail --limit 120
  B. 指定主页/画板批量抓取:
     python huaban_scrape.py --url https://huaban.com/user/xxxxx --limit 150
     python huaban_scrape.py --url <画板URL> --boards 唇膏,日系

依赖: websocket-client, Pillow  (pip install websocket-client pillow)
"""
import argparse
import base64
import json
import os
import random
import re
import subprocess
import sys
import time
import urllib.request
import zipfile

try:
    import websocket
except ImportError:
    sys.exit("缺少依赖 websocket-client，请先运行: pip install websocket-client pillow")
try:
    from PIL import Image
except ImportError:
    sys.exit("缺少依赖 Pillow，请先运行: pip install websocket-client pillow")

DEFAULT_PORT = 9222
_msg = 0
ws = None


# ---------------------------------------------------------------- 浏览器启动

def find_browser():
    """自动定位本机 Edge / Chrome 可执行文件"""
    candidates = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        "/usr/bin/microsoft-edge", "/usr/bin/google-chrome",
        "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    ]
    for p in candidates:
        if os.path.exists(p):
            return p
    return None


def port_alive(port):
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=3).read()
        return True
    except Exception:
        return False


def launch_real_browser(port, profile_dir):
    """
    以普通方式启动浏览器（关键：不带 --enable-automation），
    这样 navigator.webdriver === false，才能通过花瓣的 EdgeOne 验证。
    进程独立 detach，不随当前 shell 退出。
    """
    exe = find_browser()
    if not exe:
        sys.exit("未找到 Edge/Chrome，请用 --browser 指定可执行文件路径")
    os.makedirs(profile_dir, exist_ok=True)
    args = [
        exe,
        f"--remote-debugging-port={port}",
        f"--user-data-dir={profile_dir}",
        "--no-first-run", "--no-default-browser-check",
        "--disable-features=Translate", "about:blank",
    ]
    kwargs = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if sys.platform == "win32":
        kwargs["creationflags"] = (subprocess.DETACHED_PROCESS |
                                   subprocess.CREATE_NEW_PROCESS_GROUP)
    else:
        kwargs["start_new_session"] = True
    subprocess.Popen(args, **kwargs)
    print(f"[browser] launched: {exe}", flush=True)
    for _ in range(30):
        if port_alive(port):
            return True
        time.sleep(0.5)
    sys.exit(f"调试端口 {port} 未能启动，请检查浏览器是否被策略限制")


def cdp_page(port):
    ts = json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list"))
    page = next((t for t in ts
                 if t["type"] == "page" and "huaban.com" in t.get("url", "")), None)
    if not page:
        page = next((t for t in ts if t["type"] == "page"), None)
    if not page:
        sys.exit("CDP 中没有可用页面")
    return page


def cdp_connect(port):
    global ws
    page = cdp_page(port)
    ws = websocket.create_connection(page["webSocketDebuggerUrl"], timeout=120,
                                     suppress_origin=True,
                                     header={"Origin": f"http://127.0.0.1:{port}"})
    print(f"[cdp] connected: {page['url'][:60]}", flush=True)


def call(method, params=None, timeout=120):
    global _msg
    _msg += 1
    mid = _msg
    ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
    ws.settimeout(timeout)
    while True:
        m = json.loads(ws.recv())
        if m.get("id") == mid:
            if "error" in m:
                raise RuntimeError(f"CDP {method}: {m['error']}")
            return m.get("result", {})


def ev(expr, timeout=120):
    r = call("Runtime.evaluate", {"expression": expr, "returnByValue": True,
                                  "awaitPromise": True, "userGesture": True}, timeout)
    if "exceptionDetails" in r:
        return None
    return r.get("result", {}).get("value")


def nav(url, wait=3):
    call("Page.navigate", {"url": url})
    time.sleep(wait)


# ---------------------------------------------------------------- 过人机验证

def pass_verification(port, max_rounds=3):
    """
    处理腾讯 EdgeOne 的 "确认您是真人" 复选框。

    验证控件在跨域 OOPIF iframe (captcha.eo.gtimg.com) 内，id = #verifyCheckbox。
    重要：CDP 的 DOM.getDocument {pierce:true} **穿不进** 这个跨域 iframe，
    DOM.querySelector('#verifyCheckbox') 会返回 nodeId 0；Runtime.evaluate
    也只在主帧执行。唯一可靠的做法是——在主文档里拿 iframe 的
    getBoundingClientRect()，算出复选框位置（左侧约 +30px、垂直居中），
    然后对主页面该坐标发真实鼠标事件。EdgeOne 会追踪鼠标轨迹，所以
    先发两段渐进的 mouseMoved 再点击，别用 JS .click()。
    """
    for rnd in range(1, max_rounds + 1):
        title = ev("document.title") or ""
        if "Security Verification" not in title:
            return True
        print(f"[verify] 检测到人机验证，第 {rnd} 次尝试 ...", flush=True)
        time.sleep(3)
        rect_raw = ev("""JSON.stringify((()=>{const f=document.querySelector('iframe');
            return f ? f.getBoundingClientRect().toJSON() : null;})())""")
        if not rect_raw:
            time.sleep(3)
            continue
        try:
            r = json.loads(rect_raw) if isinstance(rect_raw, str) else rect_raw
        except Exception:
            continue
        if not r or r.get("width", 0) < 50:
            time.sleep(3)
            continue
        # 复选框位于验证 widget 左侧内边距之后、垂直居中
        x = r["x"] + min(30, r["width"] * 0.1)
        y = r["y"] + r["height"] / 2
        try:
            call("Input.dispatchMouseEvent",
                 {"type": "mouseMoved", "x": x + 180, "y": y + 90})
            time.sleep(0.25)
            call("Input.dispatchMouseEvent",
                 {"type": "mouseMoved", "x": x + 40, "y": y + 25})
            time.sleep(0.2)
            call("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": x, "y": y})
            time.sleep(0.35)
            call("Input.dispatchMouseEvent",
                 {"type": "mousePressed", "x": x, "y": y,
                  "button": "left", "clickCount": 1})
            time.sleep(0.1)
            call("Input.dispatchMouseEvent",
                 {"type": "mouseReleased", "x": x, "y": y,
                  "button": "left", "clickCount": 1})
            print(f"[verify] 已点击复选框 ({int(x)},{int(y)})", flush=True)
        except Exception as e:
            print(f"[verify] 点击异常: {e}", flush=True)
        # 验证通过后会自动重定向，需要给足时间
        for _ in range(12):
            time.sleep(1.5)
            if "Security Verification" not in (ev("document.title") or ""):
                print("[verify] 验证通过", flush=True)
                return True
    print("[verify] 多次尝试未通过；请在浏览器窗口里手动勾选验证后重跑本脚本",
          flush=True)
    return False


# ---------------------------------------------------------------- 收集与下载

def collect_boards():
    raw = ev("""JSON.stringify(Array.from(document.querySelectorAll('a[href^="/boards/"]'))
        .map(a=>({id:a.getAttribute('href').split('/').pop(),
                  name:a.innerText.trim()})).filter(x=>x.name))""") or "[]"
    seen, out = set(), []
    for b in json.loads(raw):
        if b["id"] not in seen:
            seen.add(b["id"]); out.append(b)
    return out


GET_PINS_JS = """JSON.stringify(Array.from(document.querySelectorAll('a[href^="/pins/"]'))
    .map(a=>({id:a.getAttribute('href').split('?')[0].split('/').pop(),
              title:(a.querySelector('img')?.alt||'').trim()})).filter(x=>x.id))"""


def collect_pins(max_scrolls=35):
    pins, stale, last = {}, 0, 0
    for _ in range(max_scrolls):
        raw = ev(GET_PINS_JS) or "[]"
        try:
            items = json.loads(raw)
        except Exception:
            items = []
        for it in items:
            pins.setdefault(it["id"], it["title"])
        cur = len(pins)
        if cur == last:
            stale += 1
            if stale >= 5:
                break
        else:
            stale = 0
        last = cur
        ev("window.scrollTo(0,document.body.scrollHeight);"
           "document.documentElement.scrollTop=document.documentElement.scrollHeight;")
        time.sleep(0.7)
    return pins


def collect_search_pins(max_scrolls=4):
    """搜索页固定返回约 20 个 pin（未登录），滚动几次兜底。"""
    pins = {}
    for _ in range(max_scrolls):
        raw = ev(GET_PINS_JS) or "[]"
        try:
            items = json.loads(raw)
        except Exception:
            items = []
        for it in items:
            pins.setdefault(it["id"], it["title"])
        ev("window.scrollTo(0,document.body.scrollHeight);")
        time.sleep(0.8)
    return pins


# 关键：pin 详情页的 srcset 提供 _fw1200webp，且共用该页 auth_key。
# 直接改缩略图 URL 后缀会因签名不匹配拿到无法解码的数据 / fetch 失败。
PIN_FETCH_JS = r"""(async () => {
  const imgs = Array.from(document.querySelectorAll('img[src*=gd-hbimg]'))
    .filter(i => /fw\d+webp/.test(i.srcset || '') || /fw658/.test(i.src));
  let target = null;
  for (const im of imgs) {
    const m = (im.srcset || '').match(/(https:\/\/[^ ]+_fw1200webp\?[^ ]+)\s+2x/);
    if (m) { target = m[1]; break; }
  }
  if (!target) {
    const im = imgs.find(i => i.src.includes('fw658'));
    if (im) target = im.src;
  }
  if (!target) return JSON.stringify({ok:false, e:'no hd url'});
  try {
    const r = await fetch(target, {credentials:'include'});
    const buf = await r.arrayBuffer();
    if (!buf.byteLength || r.status !== 200)
      return JSON.stringify({ok:false, e:'status '+r.status+' size '+buf.byteLength});
    const bm = await createImageBitmap(new Blob([buf]));
    const bytes = new Uint8Array(buf);
    let bin=''; const CH=8192;
    for (let i=0;i<bytes.length;i+=CH) bin+=String.fromCharCode.apply(null,bytes.subarray(i,i+CH));
    return JSON.stringify({ok:true, w:bm.width, h:bm.height, sz:buf.byteLength, b64:btoa(bin)});
  } catch(e) { return JSON.stringify({ok:false, e:String(e).slice(0,80)}); }
})()"""


def fetch_pin_hd():
    val = ev(PIN_FETCH_JS, timeout=50)
    if not val:
        return {"ok": False, "e": "timeout"}
    try:
        return json.loads(val)
    except Exception:
        return {"ok": False, "e": "bad json"}


def scrape_search(args, out_dir):
    """
    关键词搜索模式：按设计场景打分，只下载对味的图。
    这是「节省找图时间」的核心——先按标题筛，不下载跑题结果。
    """
    from urllib.parse import quote
    from scene_match import expand_queries, score

    kws = [k.strip() for k in args.search.split(",") if k.strip()]
    queries = expand_queries(kws, args.scene, args.max_queries)
    print(f"[queries] {len(queries)} 个: {queries}", flush=True)

    existing = [f for f in os.listdir(out_dir)
                if f.lower().endswith((".webp", ".jpg", ".png"))]
    idx = len(existing)
    meta, total, since, seen = [], 0, 0, set()
    stats = {"scanned": 0, "rejected": 0, "downloaded": 0}

    for q in queries:
        if total >= args.limit:
            break
        url = f"https://huaban.com/search?q={quote(q)}&type=pin"
        print(f"\n[search] {q}", flush=True)
        nav(url, wait=4)
        if "Security Verification" in (ev("document.title") or ""):
            if not pass_verification(args.port):
                break
            nav(url, wait=4)
        pins = collect_search_pins(max_scrolls=3)
        print(f"  {len(pins)} pins", flush=True)

        ranked = []
        for pid, title in pins.items():
            if pid in seen:
                continue
            sc, hits, reason = score(title, kws, scene=args.scene)
            ranked.append((sc, pid, title, hits, reason))
        ranked.sort(reverse=True, key=lambda x: x[0])
        stats["scanned"] += len(ranked)

        for sc, pid, title, hits, reason in ranked:
            if total >= args.limit:
                break
            seen.add(pid)
            if sc < args.min_score:
                stats["rejected"] += 1
                continue
            nav(f"https://huaban.com/pins/{pid}", wait=args.pin_wait)
            res = fetch_pin_hd()
            if not (res and res.get("ok")):
                continue
            w, h, sz = res["w"], res["h"], res["sz"]
            # 下载后再按真实尺寸复核一次
            sc2, _, _ = score(title, kws, w=w, h=h, scene=args.scene)
            if sc2 < args.min_score or w < args.min_size or h < args.min_size:
                stats["rejected"] += 1
                continue
            if args.only_portrait and h <= w:
                stats["rejected"] += 1
                continue
            fname = f"{idx+1:04d}.webp"
            with open(os.path.join(out_dir, fname), "wb") as f:
                f.write(base64.b64decode(res["b64"]))
            meta.append({"file": fname, "pin": pid, "title": title,
                         "query": q, "score": sc2, "hits": hits,
                         "reason": reason, "size": [w, h], "bytes": sz})
            idx += 1; total += 1; since += 1; stats["downloaded"] += 1
            print(f"    ok {fname} ★{sc2} {w}x{h} | {title[:30]}", flush=True)
            if since >= args.batch:
                print(f"  [限速] 暂停 {args.pause}s", flush=True)
                time.sleep(args.pause); since = 0
            time.sleep(args.delay)
        print(f"  total={total}", flush=True)

    with open(os.path.join(out_dir, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    print(f"\n[stats] 扫描 {stats['scanned']} / 剔除 {stats['rejected']} "
          f"/ 下载 {stats['downloaded']}", flush=True)
    return meta


def scrape(args, out_dir):
    """返回下载清单"""

    # 1. 打开目标页并过验证
    nav(args.url, wait=5)
    if not pass_verification(args.port):
        return []
    nav(args.url, wait=3)

    # 2. 确定画板列表
    if "/boards/" in args.url:
        bid = re.split(r"[?/]", args.url.split("/boards/")[1])[0]
        boards = [{"id": bid, "name": re.sub(r"图片大全.*|-\s*花瓣.*", "",
                                             ev("document.title") or "画板")}]
    else:
        boards = collect_boards()
    if args.boards:
        wanted = {x.strip() for x in args.boards.split(",") if x.strip()}
        boards = [b for b in boards if b["name"] in wanted]
    if args.exclude:
        blocked = {x.strip() for x in args.exclude.split(",") if x.strip()}
        boards = [b for b in boards if b["name"] not in blocked]
    print(f"[boards] {len(boards)} 个: {[b['name'] for b in boards]}", flush=True)
    if not boards:
        print("[warn] 未找到任何画板，请检查 --boards 参数或页面是否需要登录", flush=True)

    existing = [f for f in os.listdir(out_dir) if f.lower().endswith((".webp", ".jpg", ".png"))]
    idx = len(existing)
    meta, total, since, seen_pins = [], 0, 0, set()

    for b in boards:
        if total >= args.limit:
            break
        print(f"\n[board] {b['name']}", flush=True)
        if "/boards/" not in args.url or len(boards) > 1:
            nav(f"https://huaban.com/boards/{b['id']}", wait=3)
            # 画板页也可能触发验证
            if "Security Verification" in (ev("document.title") or ""):
                pass_verification(args.port)
                nav(f"https://huaban.com/boards/{b['id']}", wait=3)
        pins = collect_pins(max_scrolls=args.scroll)
        print(f"  pins: {len(pins)}", flush=True)
        items = [{"id": k, "title": v} for k, v in pins.items() if k not in seen_pins]
        if args.shuffle:
            random.seed(7); random.shuffle(items)

        okb = 0
        for it in items:
            if total >= args.limit:
                break
            seen_pins.add(it["id"])
            nav(f"https://huaban.com/pins/{it['id']}", wait=args.pin_wait)
            res = fetch_pin_hd()
            if res and res.get("ok"):
                w, h, sz = res["w"], res["h"], res["sz"]
                if w < args.min_size or h < args.min_size:
                    continue
                fname = f"{idx+1:04d}.webp"
                with open(os.path.join(out_dir, fname), "wb") as f:
                    f.write(base64.b64decode(res["b64"]))
                meta.append({"file": fname, "pin": it["id"], "title": it["title"],
                             "board": b["name"], "size": [w, h], "bytes": sz})
                idx += 1; total += 1; okb += 1; since += 1
                print(f"    ok {fname} {w}x{h} {sz//1024}KB | {it['title'][:26]}", flush=True)
            else:
                print(f"    -- {it['id']} {res.get('e','failed') if res else 'failed'}", flush=True)
            if since >= args.batch:
                print(f"  [限速] 暂停 {args.pause}s", flush=True)
                time.sleep(args.pause); since = 0
            time.sleep(args.delay)
        print(f"  board ok={okb} total={total}", flush=True)

    with open(os.path.join(out_dir, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    return meta


def main():
    p = argparse.ArgumentParser(description="从花瓣网批量下载高清图片")
    p.add_argument("--url", default="", help="花瓣个人主页 URL 或画板 URL（抓取模式）")
    p.add_argument("--search", default="", help="搜索关键词，逗号分隔（搜索模式）")
    p.add_argument("--scene", default="skincare-detail",
                   help="设计场景预设，见 scene_match.py SCENES")
    p.add_argument("--max-queries", type=int, default=10, help="最多使用多少个搜索词")
    p.add_argument("--min-score", type=float, default=3.0,
                   help="相关性最低分，低于则不下载（默认 3）")
    p.add_argument("--only-portrait", action="store_true", help="只保留竖版图")
    p.add_argument("--output", default="huaban-downloads", help="输出目录")
    p.add_argument("--limit", type=int, default=150, help="目标下载张数")
    p.add_argument("--boards", default="", help="只抓这些画板名，逗号分隔")
    p.add_argument("--exclude", default="", help="排除这些画板名，逗号分隔")
    p.add_argument("--port", type=int, default=DEFAULT_PORT, help="CDP 调试端口")
    p.add_argument("--browser", default="", help="手动指定浏览器可执行文件路径")
    p.add_argument("--delay", type=float, default=1.5, help="每张间隔秒")
    p.add_argument("--batch", type=int, default=15, help="每批张数")
    p.add_argument("--pause", type=int, default=20, help="批间暂停秒")
    p.add_argument("--pin-wait", type=float, default=2.2, help="pin 页加载等待秒")
    p.add_argument("--scroll", type=int, default=35, help="画板最大滚动次数")
    p.add_argument("--min-size", type=int, default=400, help="最小宽/高，低于则跳过")
    p.add_argument("--shuffle", action="store_true", help="随机化 pin 顺序")
    p.add_argument("--no-launch", action="store_true", help="复用已运行的调试浏览器")
    p.add_argument("--no-zip", action="store_true", help="不生成 zip")
    args = p.parse_args()
    if not args.url and not args.search:
        p.error("必须提供 --url（抓取主页/画板）或 --search（关键词搜索）")

    global find_browser
    if args.browser:
        find_browser = lambda: args.browser

    out_dir = os.path.abspath(args.output)
    os.makedirs(out_dir, exist_ok=True)

    if not args.no_launch and not port_alive(args.port):
        launch_real_browser(args.port, os.path.join(out_dir, ".browser-profile"))
    elif not port_alive(args.port):
        sys.exit(f"端口 {args.port} 无响应；去掉 --no-launch 让脚本自动启动浏览器")

    # 冷启动后第一个页面是 about:blank，先成功过一次验证，
    # 后续所有导航都会沿用同一份验证 Cookie。
    cdp_connect(args.port)
    nav("https://huaban.com/", wait=4)
    if "Security Verification" in (ev("document.title") or ""):
        pass_verification(args.port)

    meta = scrape_search(args, out_dir) if args.search else scrape(args, out_dir)

    # 画廊 + 打包
    if meta or os.listdir(out_dir):
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from make_gallery import build_gallery, build_zip
        build_gallery(out_dir, os.path.join(os.path.dirname(out_dir), "huaban_gallery.html"))
        if not args.no_zip:
            build_zip(out_dir, os.path.join(os.path.dirname(out_dir), "huaban_images.zip"))
    print(f"\nDONE 本次新增 {len(meta)} 张 -> {out_dir}", flush=True)


if __name__ == "__main__":
    main()
