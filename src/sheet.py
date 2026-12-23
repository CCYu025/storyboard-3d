"""輸出單一檔案的 HTML 分鏡表（圖片內嵌，可直接傳送或列印成 PDF）。"""
import base64
from html import escape

CSS = """
body{font:15px/1.6 "Noto Sans TC","PingFang TC","Microsoft JhengHei",sans-serif;margin:0;background:#f3f1ec;color:#222}
main{max-width:1080px;margin:auto;padding:28px 20px}h1{font-size:24px;margin:0}h2{font-size:18px;margin:32px 0 10px}
.meta{color:#666;margin:2px 0 22px}.shot{display:grid;grid-template-columns:3fr 2fr;gap:18px;background:#fff;padding:14px;margin-bottom:16px;border-radius:6px;break-inside:avoid}
img{width:100%;display:block;border-radius:3px}.id{font-weight:700;font-size:18px}.cam{color:#666;font-size:13px}
.say{border-left:3px solid #c8553d;padding-left:10px}.depth{width:55%;margin-top:10px}
@media(max-width:720px){.shot{grid-template-columns:1fr}}@media print{body{background:#fff}main{padding:0}}
"""


def _img(path, alt, cls=""):
    data = base64.b64encode(path.read_bytes()).decode()
    return f'<img class="{cls}" alt="{escape(alt)}" src="data:image/png;base64,{data}">'


def _label(s):
    if s["type"] == "wide":
        return "全景"
    return f"過肩（{s['over']} → {s['subject']}）" if s["type"] == "ots" else f"{s['size']}（{s['subject']}）"


def write(spec, out_dir):
    scene, rows = spec["scene"], []
    for s in spec["shots"]:
        i = s["id"]
        final, clay = out_dir / f"{i}_final.png", out_dir / f"{i}_clay.png"
        # 灰模比完稿新，代表布景改過，舊完稿不再採用
        done = final.exists() and final.stat().st_mtime >= clay.stat().st_mtime
        main, small = (final, clay) if done else (clay, out_dir / f"{i}_depth.png")
        say = f'<p class="say">{escape(s["dialogue"])}</p>' if s.get("dialogue") else ""
        rows.append(f"""<section class="shot"><div>{_img(main, i)}</div>
<div><div class="id">{escape(i)}</div><div class="cam">{escape(_label(s))}｜{s['lens']}mm｜{s.get('seconds', '-')} 秒</div>
<p>{escape(s.get('action', ''))}</p>{say}{_img(small, i + ' 參考', 'depth')}</div></section>""")
    total = sum(s.get("seconds", 0) for s in spec["shots"])
    title = f"{scene['id']} {scene['title']}"
    path = out_dir / "storyboard.html"
    path.write_text(f"""<!DOCTYPE html><html lang="zh-Hant"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{escape(title)}</title><style>{CSS}</style></head>
<body><main><h1>{escape(title)}</h1><div class="meta">{len(rows)} 鏡｜共 {total} 秒</div>{''.join(rows)}
<h2>俯視圖</h2>{_img(out_dir / 'topview.png', '俯視圖')}</main></body></html>""", encoding="utf-8")
    return path
