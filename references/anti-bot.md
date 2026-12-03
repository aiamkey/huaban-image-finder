# 花瓣反爬原理与排障

## 目录
1. [为什么必须用真实浏览器](#1-为什么必须用真实浏览器)
2. [过人机验证的正确姿势](#2-过人机验证的正确姿势)
3. [为什么不能直接改缩略图 URL](#3-为什么不能直接改缩略图-url)
4. [CDN 限流](#4-cdn-限流)
5. [故障速查](#5-故障速查)

---

## 1. 为什么必须用真实浏览器

花瓣网前面挂着腾讯云 EdgeOne。用 agent-browser / Playwright / Puppeteer
默认方式启动的浏览器带 `navigator.webdriver === true`，会被拦截：

- 轻则 `405 异常访问`
- 重则 `Security Verification` 人机验证页（标题即 `Security Verification`）

**无效尝试**（别再重复）：
- `--init-script` 注入 `Object.defineProperty(navigator,'webdriver',{get:()=>undefined})`
  → 只对主帧生效，验证控件在**跨域 iframe**（`captcha.eo.qq.com`）内，iframe 里 `webdriver` 仍为 `true`
- 纯 headless / 纯净 profile → 指纹缺失，风控分更高

**有效方案**：以普通方式启动真实 Edge/Chrome，只加调试端口，
**不加 `--enable-automation`**：

```
msedge.exe --remote-debugging-port=9222 \
  --user-data-dir=<独立profile目录> \
  --no-first-run --no-default-browser-check about:blank
```

此时 `navigator.webdriver === false`。脚本再用 CDP WebSocket 连接控制。

**启动方式**：在 WorkBuddy 这类沙箱里，用 Bash 的 `run_in_background: true`
启动这条命令，进程才能持续存活；脚本内 `subprocess.Popen(DETACHED_PROCESS)`
自启动虽已内置为兜底，但实测进程会随命令结束被回收。端口已开时脚本自动复用。

> 注意：复制用户正在使用的 Edge profile 里的 Cookies 会失败（文件被独占锁定），
> 而且花瓣验证不依赖登录 Cookie，用独立 profile 即可。

## 2. 过人机验证的正确姿势

验证页结构：

```
主页面 title = "Security Verification"
  └── iframe  captcha.eo.qq.com / captcha.eo.gtimg.com
        └── div#verifyCheckbox  「确认您是真人」
```

关键约束：
- `Runtime.evaluate` 只在主帧执行，**点不到跨域 iframe 里的元素**
- EdgeOne 会追踪鼠标移动轨迹，JS `.click()` 不可靠（状态会变 success 但不重定向）

**别试图穿透 iframe**：验证 iframe 是跨域 OOPIF，实测
`DOM.getDocument {depth:-1, pierce:true}` 拿不到它的内容，
`DOM.querySelector('#verifyCheckbox')` 返回 `nodeId: 0`，
`Runtime.executionContextCreated` 也只有主帧的 context。

正确做法（`pass_verification()` 已实现）：
1. 在主帧执行 `document.querySelector('iframe').getBoundingClientRect()`
   → 实测约 `{x:140, y:202, width:330, height:70}`
2. 复选框在 widget 左侧内边距之后、垂直居中：
   `x = rect.x + min(30, rect.width*0.1)`，`y = rect.y + rect.height/2`
   → 约 `(170, 237)`
3. 对**主页面**该坐标用 `Input.dispatchMouseEvent` 依次发
   `mouseMoved`（两段渐进轨迹）→ `mousePressed` → `mouseReleased`
4. 轮询 `document.title` 最多 18 秒，验证通过会自动重定向
   （URL 会从 `...` 变成带 `?` 的目标页）

实测一次点击即通过。若多次失败，让用户在浏览器窗口里**手动勾一下**，
然后加 `--no-launch` 重跑即可复用。

## 3. 为什么不能直接改缩略图 URL

画板/搜索页的图片是缩略图，形如：

```
https://gd-hbimg-edge.huaban.com/{hash}-{name}_fw240webp?auth_key=...
```

**auth_key 与具体尺寸档位绑定**。实测：

| 变换 | 结果 |
|------|------|
| 原样 `_fw240webp` | 200 OK，240×372 |
| 去掉后缀（当"原图"） | `Failed to fetch` |
| 改成 `_fw1000webp` / `_fw2000webp` | 有响应但 `createImageBitmap` 解码失败（签名不匹配） |
| `srcset` 里的 `_fw480webp` | 200 OK（页面自己给的） |

**正确取原图路径**：进入 `/pins/{pin_id}` 详情页，页面主图的 `srcset`
提供 `_fw1200webp ... 2x`，且共用该页的 auth_key。在浏览器上下文里
`fetch(url, {credentials:'include'})` 拿到 ArrayBuffer → `createImageBitmap`
读尺寸 → `btoa` 转 base64 回传给 Python 落盘。实测稳定拿到 1200×1858 等高清图。

`curl` 直接请求这些 URL 会返回 567（缺少浏览器 Cookie/Referer），
所以下载必须发生在浏览器上下文内。

## 4. CDN 限流

短时间内下载约 30 张后，后续 fetch 会集体 `TypeError: Failed to fetch`，
连缩略图也失败。这是 IP 级风控，冷却后恢复。

规避参数（脚本默认值已验证可稳定下载 180+ 张）：

| 参数 | 默认 | 说明 |
|------|------|------|
| `--delay` | 1.5s | 每张间隔 |
| `--batch` / `--pause` | 15 / 20s | 每 15 张暂停 20 秒 |
| `--pin-wait` | 2.2s | pin 页加载等待，太短会拿不到 srcset |

搜索模式因为先按标题打分剔除了大量无关图，实际请求数远小于候选数，
比全量抓画板更不容易触发限流。

## 5. 故障速查

| 现象 | 原因 / 处理 |
|------|-------------|
| `Chrome not found` | 指定 `--browser "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"` |
| 端口 9222 无响应 | 去掉 `--no-launch` 让脚本自动启动；或检查是否被安全软件拦 |
| 一直 `Security Verification` | 手动勾选一次验证；确认浏览器是**非自动化**启动的 |
| `未找到任何画板` | 页面可能需要登录，或 `--boards` 名字不匹配（先用不带 `--boards` 跑一次看画板名） |
| 全部 `fetch failed` | 触发限流，加大 `--pause`、降低 `--delay`，隔几分钟重跑；已下载的会跳过不重复 |
| `no hd url` | pin 页未加载完，加大 `--pin-wait` |
| 搜索结果全是跑题图 | 提高 `--min-score`，或往 `NEGATIVE` 加词 |
| 浏览器弹 `edge://permission-request-dialog` | 系统级权限弹窗，关不掉也不影响 CDP 操作页面 |
| PowerShell 写配置报 `expected value` | 配置文件带了 UTF-8 BOM，用无 BOM 编码写入 |
