# -*- coding: utf-8 -*-
"""为抓取结果生成缩略图、交互式选图画廊 HTML 和 ZIP 包。"""
import os, json, html, zipfile
from PIL import Image


def _collect(img_dir):
    metas = {}
    mp = os.path.join(img_dir, "meta.json")
    if os.path.exists(mp):
        try:
            for m in json.load(open(mp, encoding="utf-8")):
                if m.get("file"):
                    metas[m["file"]] = m
        except Exception:
            pass
    items = []
    for f in sorted(os.listdir(img_dir)):
        if not f.lower().endswith((".webp", ".jpg", ".jpeg", ".png")):
            continue
        p = os.path.join(img_dir, f)
        try:
            im = Image.open(p)
            w, h = im.size
            m = metas.get(f, {})
            items.append({"file": f, "w": w, "h": h,
                          "kb": os.path.getsize(p) // 1024,
                          "title": m.get("title") or f,
                          "board": m.get("board", "") or m.get("query", ""),
                          "score": m.get("score"),
                          "hits": m.get("hits", [])})
        except Exception:
            pass
    return items


def build_gallery(img_dir, out_html):
    """生成可按画板/方向/标题筛选、点击看大图的画廊 HTML。"""
    items = _collect(img_dir)
    if not items:
        return None

    thumb_dir = os.path.join(os.path.dirname(out_html), "huaban-thumbs")
    os.makedirs(thumb_dir, exist_ok=True)
    for it in items:
        tp = os.path.join(thumb_dir, it["file"] + ".jpg")
        if os.path.exists(tp):
            continue
        im = Image.open(os.path.join(img_dir, it["file"])).convert("RGB")
        im.thumbnail((300, 400))
        im.save(tp, "JPEG", quality=80)

    boards = sorted({i["board"] for i in items if i["board"]})
    opts = "".join(f'<option value="{html.escape(b)}">{html.escape(b)}</option>'
                   for b in boards)
    rel_img = os.path.basename(img_dir)
    rel_thumb = os.path.basename(thumb_dir)

    # 有分数的按匹配度从高到低排序
    items.sort(key=lambda x: -(x.get("score") or -1))
    cards = []
    for it in items:
        orient = ("竖图" if it["h"] > it["w"] else
                  "方图" if abs(it["w"] - it["h"]) < it["w"] * 0.1 else "横图")
        sc = it.get("score")
        sc_html = (f'<span class="score">★{sc}</span>' if sc is not None else "")
        hits = " ".join(str(x) for x in it.get("hits", [])[:4])
        hits_html = (f'<div class="hits">{html.escape(hits)}</div>' if hits else "")
        cards.append(f'''<div class="card" data-board="{html.escape(it['board'])}"
          data-title="{html.escape(it['title'])}" data-file="{it['file']}"
          data-w="{it['w']}" data-h="{it['h']}" data-orient="{orient}"
          data-score="{sc if sc is not None else 0}">
        <div class="imgbox"><img src="{rel_thumb}/{it['file']}.jpg" loading="lazy"
          onclick="openImg('{it['file']}')"></div>
        <div class="num">{it['file'].rsplit('.',1)[0]} {sc_html}</div>
        <div class="meta">{it['w']}×{it['h']} · {it['kb']}KB · {orient}</div>
        <div class="title" title="{html.escape(it['title'])}">{html.escape(it['title'][:30])}</div>
        {hits_html}<div class="board">{html.escape(it['board'])}</div></div>''')

    doc = f'''<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>花瓣选图 · 共 {len(items)} 张</title><style>
*{{box-sizing:border-box}}body{{margin:0;font-family:-apple-system,"Microsoft YaHei",sans-serif;background:#f7f7f8;color:#222}}
header{{position:sticky;top:0;z-index:10;background:#fff;padding:14px 20px;box-shadow:0 1px 6px rgba(0,0,0,.08);display:flex;gap:14px;align-items:center;flex-wrap:wrap}}
h1{{font-size:18px;margin:0 auto 0 0}}h1 small{{color:#888;font-weight:400;font-size:13px}}
select,input{{padding:7px 10px;border:1px solid #ddd;border-radius:6px;font-size:13px}}
.count{{color:#e60012;font-weight:700;font-size:14px}}
.grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(170px,1fr));gap:14px;padding:20px}}
.card{{background:#fff;border-radius:8px;overflow:hidden;box-shadow:0 1px 4px rgba(0,0,0,.08);transition:transform .15s}}
.card:hover{{transform:translateY(-3px);box-shadow:0 4px 14px rgba(0,0,0,.15)}}
.imgbox{{height:210px;background:#eee;display:flex;align-items:center;justify-content:center;overflow:hidden}}
.imgbox img{{max-width:100%;max-height:100%;object-fit:contain;cursor:zoom-in}}
.card>div:not(.imgbox){{padding:5px 9px}}
.num{{color:#e60012;font-weight:700;font-size:13px;padding-bottom:0}}
.score{{color:#fff;background:#e60012;border-radius:3px;padding:1px 5px;font-size:11px;margin-left:6px}}
.hits{{color:#0a7c42;font-size:11px;padding:2px 9px 0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
.meta{{color:#888;font-size:11px;padding-top:2px}}
.title{{font-size:12px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
.board{{font-size:11px;color:#1677c8;padding-top:0}}
#modal{{display:none;position:fixed;inset:0;background:rgba(0,0,0,.9);z-index:100;align-items:center;justify-content:center;flex-direction:column}}
#modal img{{max-width:92vw;max-height:82vh;object-fit:contain}}
#modal .bar{{color:#fff;margin-top:12px;display:flex;gap:18px;align-items:center;font-size:14px}}
#modal button{{background:#fff;border:0;padding:8px 16px;border-radius:6px;cursor:pointer;font-size:14px}}
</style></head><body>
<header><h1>花瓣选图 <small>共 {len(items)} 张</small></h1>
<select id="fBoard" onchange="filter()"><option value="">全部画板</option>{opts}</select>
<select id="fOrient" onchange="filter()"><option value="">全部方向</option><option>竖图</option><option>方图</option><option>横图</option></select>
<input id="fText" placeholder="搜索标题..." oninput="filter()" style="width:160px">
<span class="count" id="cnt">{len(items)} 张</span></header>
<div class="grid" id="grid">{''.join(cards)}</div>
<div id="modal" onclick="if(event.target.id==='modal')closeImg()">
<img id="mimg"><div class="bar"><button onclick="prevImg()">← 上一张</button>
<span id="minfo"></span><button onclick="nextImg()">下一张 →</button>
<button onclick="closeImg()">关闭</button></div></div>
<script>
const cards=Array.from(document.querySelectorAll('.card'));let curIdx=-1;
function filter(){{const b=document.getElementById('fBoard').value,o=document.getElementById('fOrient').value,t=document.getElementById('fText').value.toLowerCase();let n=0;
cards.forEach(c=>{{const ok=(!b||c.dataset.board===b)&&(!o||c.dataset.orient===o)&&(!t||c.dataset.title.toLowerCase().includes(t));c.style.display=ok?'':'none';if(ok)n++}});
document.getElementById('cnt').textContent=n+' 张'}}
function visibleCards(){{return cards.filter(c=>c.style.display!=='none')}}
function openImg(f){{curIdx=visibleCards().findIndex(c=>c.dataset.file===f);showImg()}}
function showImg(){{const vs=visibleCards();if(curIdx<0)curIdx=0;if(curIdx>=vs.length)curIdx=vs.length-1;const c=vs[curIdx];if(!c)return;
document.getElementById('mimg').src='{rel_img}/'+c.dataset.file;
document.getElementById('minfo').textContent=(curIdx+1)+'/'+vs.length+' · '+c.dataset.w+'×'+c.dataset.h+' · '+c.dataset.title;
document.getElementById('modal').style.display='flex'}}
function prevImg(){{curIdx--;showImg()}}function nextImg(){{curIdx++;showImg()}}
function closeImg(){{document.getElementById('modal').style.display='none'}}
document.addEventListener('keydown',e=>{{if(document.getElementById('modal').style.display==='none')return;if(e.key==='ArrowLeft')prevImg();if(e.key==='ArrowRight')nextImg();if(e.key==='Escape')closeImg()}});
</script></body></html>'''
    with open(out_html, "w", encoding="utf-8") as f:
        f.write(doc)
    print(f"[gallery] {out_html} ({len(items)} 张)", flush=True)
    return out_html


def build_zip(img_dir, out_zip):
    files = [f for f in sorted(os.listdir(img_dir))
             if f.lower().endswith((".webp", ".jpg", ".jpeg", ".png"))]
    if not files:
        return None
    with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_STORED) as z:
        for f in files:
            z.write(os.path.join(img_dir, f), f)
    print(f"[zip] {out_zip} ({len(files)} 张, "
          f"{round(os.path.getsize(out_zip)/1024/1024,1)}MB)", flush=True)
    return out_zip


if __name__ == "__main__":
    import sys
    d = sys.argv[1] if len(sys.argv) > 1 else "."
    root = os.path.dirname(os.path.abspath(d))
    build_gallery(d, os.path.join(root, "huaban_gallery.html"))
    build_zip(d, os.path.join(root, "huaban_images.zip"))
