---
name: huaban-image-finder
description: 从花瓣网 (huaban.com) 按关键词搜索或按个人主页/画板批量抓取高清设计参考图，专用于护肤品/美妆电商详情页设计找图。支持把产品词、页面模块词、风格词自动扩展成多组搜索词，先按标题做设计场景相关性打分、剔除跑题图再下载高清原图，输出带★匹配分的交互式选图画廊和 ZIP。触发词：花瓣找图、去花瓣搜图、花瓣搜索图片、护肤品详情页参考图、详情页设计灵感、找详情长图素材、按关键词找设计图、花瓣画板下载、扒花瓣主页图片、huaban 搜图。当用户要做护肤品/化妆品详情页、详情长图、主图，需要找符合设计场景的参考图时用本 skill。
---

# 花瓣设计参考图搜索与抓取

## 核心约束（先看）

花瓣挂了腾讯云 EdgeOne 反爬，**必须用非自动化方式启动的真实浏览器**，
否则一律卡在 `405 异常访问` / `Security Verification`，自动化浏览器的
`navigator.webdriver === true` 会被直接识别。脚本已内置这套处理，
不要试图用 headless / Playwright / agent-browser 的普通 `open` 去直连。

另外，图片 CDN 的 `auth_key` 与尺寸档位绑定，**不能把缩略图 URL 去掉后缀
当原图用**；必须进 `/pins/{id}` 详情页取页面自带的 `_fw1200webp` 链接。
原理和排障见 `references/anti-bot.md`。

## 两种模式怎么选

| 用户诉求 | 模式 | 入口参数 |
|----------|------|----------|
| 「根据关键词找符合我设计场景的图」 | **搜索模式**（默认首选） | `--search "词1,词2"` |
| 「去某个花瓣主页/画板把图扒下来」 | 画板模式 | `--url <主页或画板URL>` |

护肤品详情页设计找图一律优先走搜索模式：先打分再下载，比全量扒画板省时间且对味。

## 第 1 步：把设计需求翻译成关键词

别拿产品名当唯一搜索词。按三层拆开，逗号分隔传给 `--search`：

1. **产品/品类词**：`保湿精华`、`玻尿酸面膜`、`美白身体乳`
2. **页面模块词**：`成分页`、`品牌故事`、`功效对比`、`卖点页`
3. **风格/调性词**：`日系`、`黑金`、`极简`、`清爽蓝白科技感`

再选一个 `--scene` 让脚本自动补齐同类场景词。场景对照表、打分规则、
调参建议见 `references/scene-keywords.md`（**决定结果对不对味，建议先读**）。

## 第 2 步：确认环境

```bash
# 依赖（用带这两个库的 Python 解释器；本机实测 /e/miniconda/python.exe 可用）
pip install websocket-client pillow

# 检查脚本参数
python scripts/huaban_scrape.py --help
```

**先启动真实浏览器**（用后台任务方式启动，进程才能持续存活；脚本内
`Popen` 自启动在部分沙箱环境会随命令结束被回收，只作为兜底）：

```bash
"C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe" \
  --remote-debugging-port=9222 \
  --user-data-dir="<输出目录>/.browser-profile" \
  --no-first-run --no-default-browser-check about:blank
```

用 `Bash` 的 `run_in_background: true` 启动，等 `curl http://127.0.0.1:9222/json/version`
能返回后，脚本加 `--no-launch` 复用。脚本会自动过人机验证（对验证 iframe
在主文档中的坐标发真实鼠标事件），冷启动第一次过完，后续导航都沿用 Cookie。

macOS/Linux 把路径换成 `/usr/bin/microsoft-edge` 等；也可用 `--browser` 指定。

## 第 3 步：执行

**搜索模式（推荐）**：

```bash
python scripts/huaban_scrape.py \
  --search "玻尿酸保湿精华,成分页,清爽蓝白科技感" \
  --scene style-fresh \
  --limit 120 --min-score 3 --only-portrait --no-launch \
  --output ./design-refs
```

**画板模式**：

```bash
python scripts/huaban_scrape.py \
  --url https://huaban.com/user/ldsk2670xt \
  --boards "唇膏,日系,品牌故事" --limit 150 --no-launch \
  --output ./refs
```

常用参数：

| 参数 | 默认 | 说明 |
|------|------|------|
| `--limit` | 150 | 目标下载张数 |
| `--max-queries` | 10 | 最多用多少个搜索词（每个词约 20-38 个候选） |
| `--min-score` | 3.0 | 相关性下限，低于不下载 |
| `--only-portrait` | 关 | 只保留竖版（详情页建议开） |
| `--min-size` | 400 | 最小宽/高 |
| `--scene` | skincare-detail | 场景预设，见 scene-keywords.md |
| `--delay` / `--batch` / `--pause` | 1.5 / 15 / 20 | CDN 限流控制，别调太快 |
| `--no-launch` | 关 | 复用已运行的调试浏览器 |

## 第 4 步：交付

脚本在输出目录**上一级**自动生成：

- `huaban_gallery.html` — 交互式选图画廊：按★匹配分排序，可按画板/搜索词、
  方向、标题筛选，点图看大图、方向键翻页，卡片显示命中了哪些词
- `huaban_images.zip` — 全部图片打包
- 输出目录内 `meta.json` — 每张图的标题、来源 pin、所属搜索词、匹配分、命中词、尺寸

用 `present_files` 把画廊 HTML 和 ZIP 一起交给用户。
画廊 HTML 依赖同级的 `huaban-thumbs/` 和图片目录，三者要保持相对位置。

## 第 5 步：结果不好时怎么调

- 图太少 → 降 `--min-score` 到 2，或加大 `--max-queries`，或换 `--scene`
- 跑题多 → 升 `--min-score` 到 6；把具体跑题词加进 `scripts/scene_match.py` 的 `NEGATIVE`
- 想换品类（如彩妆、食品）→ 改 `scene_match.py` 里的 `CATEGORY` / `SCENES`
- 下载集体失败 → CDN 限流，隔几分钟用 `--no-launch` 重跑，已下载的会跳过

## 补充

- 只单独重生成画廊/打包：`python scripts/make_gallery.py <图片目录>`
- 反爬细节、验证控件结构、URL 变换实测数据、故障速查：`references/anti-bot.md`
- 与 `lbr-detail-page`（生成 LBR 品牌详情页长图/PSD）是上下游关系：
  本 skill 找参考素材，那个 skill 出成品
