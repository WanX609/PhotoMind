"""Build the guide site and optionally bundle the same Markdown for offline use."""

from __future__ import annotations

import argparse
import hashlib
import html
import re
import zipfile
from pathlib import Path
from urllib.parse import unquote, urlsplit

import markdown
from markdown.extensions.toc import slugify_unicode

ROOT = Path(__file__).resolve().parents[1]
GH = "https://github.com/WanX609/PhotoMind"
EXAMPLES = ("light.json", "retouch.json", "tidelight.json", "check_cli.py")
PAGES = {
    "MANUAL.md": "zh.html",
    "MANUAL.en.md": "en.html",
    "CLI.md": "cli.html",
    "RELEASE_CHECKS.md": "checks.html",
}
STYLE = """
*{box-sizing:border-box}
body{margin:0;background:#f7f7f4;color:#1b272d;font:16px/1.82 -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif}
main{width:min(1190px,93%);margin:44px auto 9em;display:grid;grid-template-columns:245px minmax(0,790px);gap:7%}
nav{font-size:14px;position:sticky;top:25px;align-self:start;max-height:90vh;overflow:auto}
nav ul{padding:0;list-style:none}nav a{color:#435458;display:block;padding:.24em 0}
header{border-bottom:1px solid #d1d8d5;display:flex;gap:1.5em;align-items:center;padding:16px 4%;flex-wrap:wrap}
header b{font-weight:800;letter-spacing:-.055em;font-size:22px;font-style:italic;margin-right:auto}
header a{font-size:14px}a{color:#095e6b;text-decoration-thickness:1px;text-underline-offset:3px}
nav a,header a{text-decoration:none}a:hover{color:#963d1c;text-decoration:underline}
h1,h2,h3{line-height:1.4;letter-spacing:-.026em;scroll-margin-top:18px;text-wrap:balance}
h1{font-size:clamp(32px,3.6vw,50px);margin:0 0 12px}
h2{font-size:26px;border-top:1px solid #d1d8d5;margin-top:1.7em;padding-top:1.3em}
h3{font-size:21px;margin-top:1.5em}
strong,th{font-weight:620}
li+li{margin-top:.6em}nav li+li{margin-top:0}
article{min-width:0;overflow-wrap:anywhere}article ul,article ol{padding-left:1.42em}
table{border-collapse:collapse;width:100%;font-size:15px;line-height:1.7}
th,td{text-align:left;border-bottom:1px solid #d1d8d5;padding:10px 12px;vertical-align:top}
th{background:#e7ece9}td:first-child{width:26%}tr:last-child td{border-bottom-color:#aebbb7}
code{padding:.1em .3em;background:#e6ecea;color:#0b4652;font-size:.9em;border-radius:4px}
pre{padding:16px 18px;background:#17272d;overflow:auto;line-height:1.6;border-radius:7px}
pre code{padding:0;background:none;color:#f1f8fa}
blockquote{margin:1.25em 0;padding:.25em 1.35em;background:#e8efeb;border-left:3px solid #366a61}
@media(max-width:850px){main{display:block;width:90%;margin-top:22px}nav{position:static;max-height:none;margin-bottom:28px}nav ul{display:flex;flex-wrap:wrap;column-gap:1em}header{gap:14px}td,th{padding:8px}}
@media print{nav,header{display:none}main{display:block;margin:0;width:100%}body{font-size:11pt;background:white}pre{white-space:pre-wrap}pre,pre code,code,a{background:none;color:#12232c}h2,h3{break-after:avoid}tr,pre,blockquote{break-inside:avoid}article table{font-size:10pt}}
"""


def guide_link(src, value, *, offline=False):
    url = urlsplit(value)
    if url.scheme or not url.path:
        return value
    target = (src.parent / unquote(url.path)).resolve()
    name = target.relative_to(ROOT).as_posix()
    if not target.exists():
        raise ValueError(f"Missing {name} referenced by {src}")
    if target.parent == ROOT / "docs" and target.name in PAGES:
        link = target.name if offline else PAGES[target.name]
    elif target.parent == ROOT / "docs/examples" and target.name in EXAMPLES:
        link = target.name
    else:
        link = GH + ("/tree/main/" if target.is_dir() else "/blob/main/") + name
    return (
        link + ("?" + url.query if url.query else "") + ("#" + url.fragment if url.fragment else "")
    )


def manual(src, dest):
    renderer = markdown.Markdown(
        extensions=["tables", "fenced_code", "toc", "sane_lists"],
        extension_configs={"toc": {"slugify": slugify_unicode, "toc_depth": "2-3"}},
    )
    body = renderer.convert(src.read_text(encoding="utf-8"))
    heading = re.search("<h1[^>]*>(.+?)</h1>", body)[1]

    def replace(match):
        link = guide_link(src, html.unescape(match[1]))
        return 'href="' + html.escape(link, quote=True) + '"'

    body = re.sub(r'href="([^"]+)"', replace, body)
    lang = "en" if src.name == "MANUAL.en.md" else "zh-CN"
    page = f"""<!doctype html>
<html lang="{lang}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{heading} · PhotoMind</title><style>{STYLE}</style></head>
<body><header><b>PhotoMind</b><a href="zh.html">中文</a><a href="en.html">English</a><a href="cli.html">CLI</a>
<a href="checks.html">{"Release checks (中文)" if lang == "en" else "发行核验"}</a><a href="{GH}">GitHub ↗</a></header>
<main><nav aria-label="Contents">{renderer.toc}</nav><article>{body}</article></main></body></html>"""
    dest.write_text(page, encoding="utf-8")


def build(folder):
    folder.mkdir(exist_ok=True, parents=True)
    for src, dest in PAGES.items():
        manual(ROOT / "docs" / src, folder / dest)
    for name in EXAMPLES:
        (folder / name).write_bytes((ROOT / "docs/examples" / name).read_bytes())
    for file in folder.glob("*.html"):
        for link in re.findall(r'href="([^"]+)"', file.read_text(encoding="utf-8")):
            url = urlsplit(link)
            if url.scheme:
                continue
            dest = folder / (url.path or file.name)
            if not dest.is_file() or (
                url.fragment
                and f'id="{unquote(url.fragment)}"' not in dest.read_text(encoding="utf-8")
            ):
                raise ValueError(f"Broken local link in {file.name}: {link}")


def bundle(folder):
    # Only package the allowlisted guide files, even in a shared release folder.
    path = folder / "PhotoMind-Manuals.zip"
    files = {name: (folder / name).read_bytes() for name in (*PAGES.values(), *EXAMPLES)}
    for name in PAGES:
        src = ROOT / "docs" / name
        files[name] = re.sub(
            r"(?<=\]\()[^)\s]+(?=\))",
            lambda match, src=src: guide_link(src, match[0], offline=True),
            src.read_text(encoding="utf-8"),
        ).encode("utf-8")
    files["README.txt"] = (
        "中文手册请打开 MANUAL.md 或 zh.html。命令行示例需要安装 PhotoMind 引擎。\n"
        "Open MANUAL.en.md or en.html for English. CLI examples require the PhotoMind engine.\n"
    ).encode()
    with zipfile.ZipFile(path, "w") as archive:
        for name, data in files.items():
            archive.writestr(zipfile.ZipInfo(name), data, compress_type=zipfile.ZIP_DEFLATED)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    (folder / "MANUALS-SHA256SUMS.txt").write_text(
        f"{digest}  {path.name}\n", encoding="utf-8", newline="\n"
    )


if __name__ == "__main__":
    args = argparse.ArgumentParser()
    args.add_argument("dest", type=Path)
    args.add_argument(
        "--bundle", action="store_true", help="also write the release ZIP and checksum"
    )
    options = args.parse_args()
    build(options.dest)
    if options.bundle:
        bundle(options.dest)
