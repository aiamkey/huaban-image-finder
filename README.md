# huaban-image-finder

按关键词从[花瓣网](https://huaban.com)搜索、并从个人主页/画板批量抓取**高清设计参考图**的自动化工具，
为护肤品 / 美妆电商**详情页设计找图**场景做了专门的场景匹配与筛选。

核心思路：**先判断相关性，再决定下不下载**。按标题给每张候选图打分，剔除跑题图，
只把对味的图拉高清原图，最后输出带 ★ 匹配分的交互式选图画廊。

## 特点

- **关键词搜索模式**：`--search "玻尿酸保湿精华,成分页,清爽蓝白科技感"`，多组词自动扩展
- **画板抓取模式**：`--url <个人主页或画板 URL>`，遍历画板全部图片
- **设计场景打分**：产品词 / 页面模块词 / 风格词三层加权，跑题词判负，`--min-score` 卡阈值
- **7 个场景预设**：成分模块、品牌故事、极简日系、黑金奢华、清爽水感、产品精修等
- **拿真高清图**：走 `/pins/{id}` 详情页取 `_fw1200webp`，不是缩略图拉伸
- **交互式选图画廊**：按 ★ 分排序，可按来源/方向/标题筛选，点图看大图、方向键翻页
- **反爬已内置**：真实浏览器 + 自动过人机验证 + CDN 限流节流，细节见 `references/anti-bot.md`

## 环境要求

- Python 3.8+
- `websocket-client`、`Pillow`
- 本机安装 Edge 或 Chrome（脚本会自动定位，也可用 `--browser` 指定）
- 无需登录花瓣账号

```bash
pip install -r requirements.txt
```

## 快速开始

### 1. 启动真实浏览器

必须用**非自动化方式**启动（自动化浏览器带 `navigator.webdriver = true`，会被花瓣直接拦成 405）。
用后台任务启动，进程才能持续存活：

```bash
# Windows
"C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe" \
  --remote-debugging-port=9222 \
  --user-data-dir="./.browser-profile" \
  --no-first-run --no-default-browser-check about:blank

# macOS
"/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge" \
  --remote-debugging-port=9222 --user-data-dir="./.browser-profile" about:blank
```

等 `curl http://127.0.0.1:9222/json/version` 有返回后，后续命令都加 `--no-launch` 复用这个浏览器。
（不加 `--no-launch` 时脚本会尝试自己启动，但部分沙箱环境会把子进程回收，仅作兜底。）

### 2. 按关键词搜索（推荐）

```bash
python scripts/huaban_scrape.py \
  --search "玻尿酸保湿精华,成分页,清爽蓝白科技感" \
  --scene style-fresh \
  --limit 120 --min-score 3 --only-portrait --no-launch \
  --output ./design-refs
```

### 3. 或按画板批量抓取

```bash
python scripts/huaban_scrape.py \
  --url https://huaban.com/user/xxxxx \
  --boards "唇膏,日系,品牌故事" \
  --limit 150 --no-launch \
  --output ./refs
```

## 参数说明

| 参数 | 默认 | 说明 |
|------|------|------|
| `--search` | — | 搜索词，逗号分隔；与 `--url` 二选一 |
| `--url` | — | 花瓣个人主页或画板 URL |
| `--boards` | 全部 | 只抓指定画板，逗号分隔 |
| `--scene` | `skincare-detail` | 场景预设，见 `references/scene-keywords.md` |
| `--limit` | 150 | 目标下载张数 |
| `--max-queries` | 10 | 最多用多少个搜索词（每词约 20–38 个候选） |
| `--min-score` | 3.0 | 相关性下限，低于则不下载 |
| `--only-portrait` | 关 | 只保留竖版（详情长图建议开） |
| `--min-size` | 400 | 最小宽/高像素 |
| `--delay` | 1.5 | 每张之间的间隔秒数（CDN 限流控制，别调太快） |
| `--batch` / `--pause` | 15 / 20 | 每下 N 张暂停 N 秒 |
| `--port` | 9222 | 调试端口 |
| `--no-launch` | 关 | 复用已运行的调试浏览器 |
| `--no-zip` | 关 | 不生成 ZIP |

完整参数见 `python scripts/huaban_scrape.py --help`。

## 输出

脚本在输出目录的**上一级**生成：

```
design-refs/
├── imgs/                 # 图片原文件（webp）
│   └── meta.json         # 每张图的标题、来源 pin、所属搜索词、匹配分、命中词、尺寸
├── huaban_gallery.html   # 交互式选图画廊
└── huaban_images.zip     # 全部图片打包
```

画廊依赖同级目录里的 `huaban-thumbs/` 与图片目录，三者需保持相对位置。

## 关键词怎么给才对味

别拿产品名当唯一搜索词，按三层拆开、逗号分隔：

1. **产品 / 品类词**：`保湿精华`、`玻尿酸面膜`、`美白身体乳`
2. **页面模块词**：`成分页`、`品牌故事`、`功效对比`、`卖点页`
3. **风格 / 调性词**：`日系`、`黑金`、`极简`、`清爽蓝白科技感`

再加 `--scene` 让脚本自动补齐同类场景词。场景对照表与调参见 `references/scene-keywords.md`。

## 效果调优

- 图太少 → `--min-score 2`，或加大 `--max-queries`，或换 `--scene`
- 跑题多 → `--min-score 6`；把具体跑题词加进 `scripts/scene_match.py` 的 `NEGATIVE`
- 想换品类（彩妆、食品等）→ 改 `scene_match.py` 里的 `CATEGORY` / `SCENES`
- 下载集体失败 → CDN 限流，隔几分钟加 `--no-launch` 重跑，已下载的会跳过

## 作为 WorkBuddy / Claude Skill 使用

本仓库同时是一份标准 Skill（含 `SKILL.md` 前置元数据）。安装到用户级 Skill 目录即可被自动触发：

```bash
# Windows
xcopy /E /I huaban-image-finder "%USERPROFILE%\.workbuddy\skills\huaban-image-finder"

# macOS / Linux
cp -r . ~/.workbuddy/skills/huaban-image-finder
```

之后在对话里说「帮我搜某某护肤品的详情页参考图，走日系风格」即可。

## 工作原理

花瓣挂了腾讯云 EdgeOne 反爬，图片 CDN 的 `auth_key` 又与尺寸档位绑定，因此：

1. 用**非自动化启动**的真实浏览器开 CDP 调试端口，`navigator.webdriver === false`
2. 人机验证的复选框在**跨域 OOPIF iframe** 内，CDP 穿不进去；
   改为取该 iframe 在主文档中的坐标，用 `Input.dispatchMouseEvent` 发带轨迹的真实鼠标事件
3. 缩略图 URL 去掉后缀**拿不到原图**（签名不匹配），必须进 `/pins/{id}` 详情页
   取页面自带的 `_fw1200webp` 链接
4. 图片在浏览器上下文内 `fetch` 后转 base64 传回本地，绕开 Referer / CORS 限制

实测数据、故障速查表见 `references/anti-bot.md`。

## 免责声明

仅供个人学习与设计参考素材搜集使用。花瓣图片版权归原作者所有，
请勿将抓取结果用于商业转载或二次分发；请控制请求频率，避免对目标站点造成压力。
