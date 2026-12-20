"""Optional desktop print edition of the published manuals. Requires Playwright and Chrome."""

import argparse
import base64
import re
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
WEB = "https://wanx609.github.io/PhotoMind/guide/"
PROJECT_RELEASE = "https://github.com/WanX609/PhotoMind/releases/download/v0.17.0"
PAINTINGS = {
    "dusk-bend": ("雾里的晚祷", "Vespers in the Mist"),
    "moss-ruins": ("苔痕之间", "Among Mossy Ruins"),
    "spring-lake": ("春日湖畔", "Spring by the Lake"),
}
STYLE = """
@media print {
  *{-webkit-print-color-adjust:exact;print-color-adjust:exact}
  body{font-family:system-ui,"Microsoft YaHei",sans-serif;line-height:1.65;color:#162f33}
  html[lang=en] body{font-size:10.6pt;line-height:1.57}
  h1{font:bold 29pt Georgia,"Microsoft YaHei",sans-serif;color:#163d39;margin:5mm 0 2mm}
  h1+p{font-size:10pt;margin-bottom:4mm}
  p{margin:2.7mm 0;orphans:3;widows:3}
  li{break-inside:avoid}
  h2{font-size:17pt;margin:6mm 0 3mm;padding-top:4mm;border-color:#c6cfc6;line-height:1.4}
  h2:before{content:attr(data-num);font:italic 17pt Georgia;color:#a74926;margin-right:3.5mm}
  h3{font-size:13pt;margin:4mm 0 1.5mm}
  a{color:#14685e;text-decoration:underline;text-underline-offset:2px}
  pre{border-left:2pt solid #287468;background:#edf2ed;padding:3mm;font-size:9.5pt;overflow-wrap:anywhere;word-break:break-word;line-height:1.48;overflow:visible}
  article td, article th{padding:1.8mm 2.5mm} article table{font-size:9.8pt;line-height:1.55}
  .plates{display:grid;grid-template-columns:repeat(3,1fr);gap:2.4mm;margin:5mm 0 3mm}
  .plates img{width:100%;display:block;margin-bottom:1.7mm}
  .plates a{font-size:9pt}
  .tocprint{margin-top:6mm;display:grid;grid-template-columns:1fr 1fr;gap:1.1mm 7mm;border-top:1px solid #c6cfc6;padding-top:3.8mm}
  .tocprint a{color:#163d39;text-decoration:none;font-size:9.7pt}
  .new{break-before:page;margin-top:0}
}
"""


def plate(lang):
    rows = []
    for key, (zh, en) in PAINTINGS.items():
        path = ROOT / "experiments/finals" / key / (zh + ".png")
        uri = "data:image/png;base64," + base64.b64encode(path.read_bytes()).decode("ascii")
        title = zh if lang == "zh" else en
        rows.append(
            f'<a href="{PROJECT_RELEASE}/{key}.photomind"><img src="{uri}" alt="{title}">{title}</a>'
        )
    return '<div class="plates">' + "".join(rows) + "</div>"


def process_plate(lang):
    guide = "https://github.com/WanX609/PhotoMind/blob/main/experiments/reports/DUSK_BEND.md"
    title = (
        "《雾里的晚祷》 · 同一工程的三个阶段"
        if lang == "zh"
        else "Vespers in the Mist · Three stages from one project"
    )
    rows = []
    for num in (2, 4, 8):
        path = ROOT / f"experiments/evidence/dusk-bend/{num:02d}.png"
        uri = "data:image/png;base64," + base64.b64encode(path.read_bytes()).decode("ascii")
        label = f"第 {num} 轮" if lang == "zh" else f"Pass {num}"
        rows.append(f'<a href="{guide}"><img src="{uri}" alt="{label}">{label}</a>')
    return f'<h3>{title}</h3><div class="plates">' + "".join(rows) + "</div>"


def pdf(browser, folder, target, lang):
    page = browser.new_page()
    page.emulate_media(media="print")
    src = (folder / f"{lang}.html").read_text(encoding="utf-8")
    # The PDF must work away from the author's workstation.
    src = re.sub(r'href="(?!https?://|#)', f'href="{WEB}', src)
    src = src.replace("<h2", plate(lang) + "<h2", 1)
    src = src.replace("</article>", process_plate(lang) + "</article>")
    page.set_content(src, wait_until="load")
    page.add_style_tag(content=STYLE)
    page.evaluate(
        """groups => {
        const all=document.querySelectorAll("article h2");
        const toc=document.createElement("div");
        toc.className="tocprint";
        all.forEach((h,i)=>{
          h.dataset.num=String(i+1).padStart(2,'0');
          if(groups.includes(i+1)) h.classList.add("new");
          const a=document.createElement("a");
          a.setAttribute("href","#"+h.id);
          a.textContent=h.dataset.num+"   "+h.textContent;
          toc.append(a);
        });
        all[1].before(toc);
    }""",
        [2, 4, 6, 8, 10] if lang == "zh" else [2, 4, 5, 6, 8, 9],
    )
    page.evaluate("document.fonts.ready")
    assert page.evaluate("[...document.images].every(i=>i.complete&&i.naturalWidth)")
    # The print plates need about 240 dpi, not six full-resolution source images.
    page.evaluate("""async () => {
        for(const img of document.images){
          const pageThumb=document.createElement('canvas');
          pageThumb.width=540;
          pageThumb.height=540*img.naturalHeight/img.naturalWidth;
          const ctx=pageThumb.getContext('2d',{alpha:false});
          ctx.imageSmoothingQuality='high';
          ctx.drawImage(img,0,0,pageThumb.width,pageThumb.height);
          img.src=pageThumb.toDataURL('image/jpeg',.93);
          await img.decode();
        }
    }""")
    sub = "使用手册" if lang == "zh" else "USER MANUAL"

    def band(content):
        return (
            '<div style="font:9px Arial,Microsoft YaHei;color:#335951;width:100%;letter-spacing:1px;display:flex;'
            'justify-content:space-between;align-items:center;margin:0 17mm">' + content + "</div>"
        )

    file = target / f"PhotoMind-Manual-{lang}.pdf"
    page.pdf(
        path=file,
        format="A4",
        print_background=True,
        tagged=True,
        outline=True,
        display_header_footer=True,
        margin={"left": "17mm", "right": "17mm", "top": "18mm", "bottom": "18mm"},
        header_template=band(f"<b>PhotoMind</b><span>{sub} &nbsp; · &nbsp; 0.18.0</span>"),
        footer_template=band(
            '<span>github.com/WanX609/PhotoMind</span><span><span class="pageNumber"></span> / <span class="totalPages"></span></span>'
        ),
    )
    page.close()
    print(file.name, file.stat().st_size)


if __name__ == "__main__":
    args = argparse.ArgumentParser()
    args.add_argument("folder", type=Path)
    args.add_argument("target", type=Path)
    opts = args.parse_args()
    opts.target.mkdir(exist_ok=True, parents=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        for lang in ("zh", "en"):
            pdf(browser, opts.folder, opts.target, lang)
        browser.close()
