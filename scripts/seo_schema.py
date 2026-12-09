#!/usr/bin/env python3
"""SEO pass for agecalculator.com: titles, og/twitter image tags, one JSON-LD @graph per
page (Organization, WebSite, WebPage, ImageObject, BreadcrumbList + the page's
WebApplication), per-page share images in /og/, and image entries in sitemap.xml.

Idempotent. Run against any built site root:

    python3 scripts/seo_schema.py --docs docs          # preview tree
    python3 scripts/seo_schema.py --docs /path/to/live  # production tree

Called from scripts/born_in.py (January rebuild) and scripts/build_copy.py so
the markup and the images survive every rebuild. Images are only re-rendered when
their text inputs change (og/.manifest.json). Needs Pillow; exiftool (optional but
used in CI) embeds the creator/copyright metadata.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SITE = "https://agecalculator.com"
BRAND = "Age Calculator"
ALT_NAME = "agecalculator.com"
CREATOR = "Hurrell Capital"
SUFFIX = f" | {BRAND}"
LOGO = {"url": f"{SITE}/apple-touch-icon.png", "w": 180, "h": 180}
SAMEAS: list[str] = []  # no real brand profiles confirmed yet; add only confirmed URLs
IMG_W, IMG_H = 1200, 630
RENDER_VERSION = "3"
FONT = HERE / "brand" / "LibreFranklin-VariableFont_wght.ttf"
LONDON = ZoneInfo("Europe/London")

# path -> (breadcrumb name, title or None to keep, image headline, image subline)
TOOLS: dict[str, tuple[str, str | None, str, str]] = {
    "difference/": ("Age difference", "Age difference calculator: Years, months, days",
                    "Age difference calculator", "How far apart two dates of birth are, in years, months and days."),
    "past/": ("How old was I?", "Age on a past date, in years, months and days",
              "How old was I?", "Your age on any past date, to the day."),
    "how-old-will-i-be/": ("How old will I be?", None, "How old will I be?", "Your age in any future year."),
    "days-between-dates/": ("Days between dates", None, "Days between dates", "Days, weeks and weekdays between two dates."),
    "chronological-age/": ("Chronological age", None, "Chronological age calculator", "Years, months and days (Y;M;D) for test scoring."),
    "birthday-countdown/": ("Birthday countdown", "Birthday countdown: Days to your next birthday",
                            "Birthday countdown", "Days until your next birthday."),
    "korean-age/": ("Korean age", "Korean age calculator: Korean and international",
                    "Korean age calculator", "International, Korean and year age side by side."),
    "what-year-was-i-born/": ("What year was I born?", None, "What year was I born?", "Your birth year from your age."),
    "dog-age/": ("Dog age", None, "Dog age calculator", "Dog years by size."),
    "cat-age/": ("Cat age", None, "Cat age calculator", "Cat years and life stage."),
    "privacy/": ("Privacy", "Privacy | Age Calculator", "Privacy", "How agecalculator.com handles your data."),
    "contact/": ("Contact", "Contact | Age Calculator", "Contact", "Get in touch with agecalculator.com."),
}
HOME_IMAGE = ("Age calculator", "How old am I? Your exact age in years, months and days.")


def build_today() -> date:
    return datetime.now(LONDON).date()


def classify(rel: str):
    """rel is the path of the page below the site root, e.g. '', 'past/2020/'. Returns spec or None."""
    if rel == "":
        return {"kind": "home", "slug": "home", "crumbs": []}
    if rel in TOOLS:
        c, t, h, s = TOOLS[rel]
        return {"kind": "tool", "slug": rel.strip("/"), "crumbs": [(c, rel)], "title": t, "headline": h, "sub": s}
    m = re.fullmatch(r"past/(\d{4})/", rel)
    if m:
        y = m.group(1)
        return {"kind": "past", "slug": f"past-{y}", "year": int(y),
                "crumbs": [(TOOLS["past/"][0], "past/"), (f"Age in {y}", rel)],
                "headline": f"Your age in {y}", "sub": f"Exact age on any date in {y}, in years, months and days."}
    m = re.fullmatch(r"born-in/(\d{4})/", rel)
    if m:
        y = int(m.group(1))
        return {"kind": "born", "slug": f"born-in-{y}", "year": y, "crumbs": [(f"Born in {y}", rel)]}
    return None


def born_sub(y: int, today_year: int) -> str:
    if y > today_year:
        return f"Not born yet in {today_year}"
    if y == today_year:
        return f"0 years old in {today_year}"
    return f"{today_year - y - 1} or {today_year - y} years old in {today_year}"


def page_image(spec: dict, today_year: int) -> dict:
    kind = spec["kind"]
    if kind == "home":
        headline, sub = HOME_IMAGE
    elif kind == "born":
        headline, sub = f"Born in {spec['year']}", born_sub(spec["year"], today_year)
    else:
        headline, sub = spec["headline"], spec["sub"]
    caption = f"{headline}: {sub}" if kind == "born" else f"{headline}. {sub}"
    return {"file": f"og/{spec['slug']}.png", "headline": headline, "sub": sub,
            "caption": caption, "alt": f"{caption.rstrip('.')} ({BRAND})"}


# ---------------------------------------------------------------- images

def _font(size: int, weight: int):
    from PIL import ImageFont
    f = ImageFont.truetype(str(FONT), size)
    try:
        f.set_variation_by_axes([weight])
    except Exception:
        pass
    return f


def _wrap(draw, text, size, weight, width):
    font = _font(size, weight)
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if draw.textlength(t, font=font) <= width or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = w
    lines.append(cur)
    return font, lines


def render_card(headline: str, sub: str, out: Path) -> None:
    from PIL import Image, ImageDraw
    INK, INK2, INK3, RED, DESK = "#1c1c1a", "#45443f", "#66655e", "#b4231b", "#f1f1ec"
    im = Image.new("RGB", (IMG_W, IMG_H), DESK)
    d = ImageDraw.Draw(im)
    x0, y0, x1, y1 = 48, 48, IMG_W - 48, IMG_H - 48
    d.rectangle([x0, y0, x1, y1], fill="#ffffff", outline=INK, width=3)
    d.rectangle([x0, y0, x1, y0 + 78], fill=RED, outline=INK, width=3)
    for cx in (x0 + 64, x1 - 64):
        d.ellipse([cx - 9, y0 + 30, cx + 9, y0 + 48], fill="#ffffff")
    pad, maxw = 96, (x1 - x0) - 2 * 96
    size = 92
    while True:
        font, lines = _wrap(d, headline, size, 800, maxw)
        if len(lines) <= 2 and size >= 56 or size <= 56:
            break
        size -= 4
    lh = int(size * 1.08)
    sub_font, sub_lines = _wrap(d, sub, 40, 500, maxw)
    block = lh * len(lines) + 26 + 52 * len(sub_lines)
    top = y0 + 78 + ((y1 - y0 - 78 - 70) - block) // 2 + 6
    y = top
    for ln in lines:
        d.text((x0 + pad, y), ln, font=font, fill=INK)
        y += lh
    y += 26
    for ln in sub_lines:
        d.text((x0 + pad, y), ln, font=sub_font, fill=INK2)
        y += 52
    d.text((x0 + pad, y1 - 66), "agecalculator.com", font=_font(30, 700), fill=INK3)
    q = im.quantize(colors=24, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    out.parent.mkdir(parents=True, exist_ok=True)
    q.save(out, optimize=True)


def _exiftool() -> list[str] | None:
    for cand in (shutil.which("exiftool"), "/workspace/seo-schema-work/tools/exiftool.sh"):
        if cand and Path(cand).exists():
            return [cand]
    return None


def embed_metadata(paths: list[Path], title_by_path: dict[Path, str] | None = None) -> bool:
    """XMP (the IPTC-recommended route for PNG): creator, rights, credit. Plus PNG Author/Copyright."""
    et = _exiftool()
    if not et or not paths:
        return False
    cr = f"(c) {CREATOR}"
    args = et + ["-q", "-q", "-overwrite_original",
                 f"-XMP-dc:Creator={CREATOR}", f"-XMP-dc:Rights={cr}", f"-XMP-photoshop:Credit={CREATOR}",
                 f"-XMP-iptcCore:CreatorWorkURL={SITE}/", "-XMP-xmpRights:Marked=True",
                 f"-XMP-xmpRights:UsageTerms=Copyright {CREATOR}",
                 f"-PNG:Author={CREATOR}", f"-PNG:Copyright={cr}"]
    for i in range(0, len(paths), 40):
        subprocess.run(args + [str(p) for p in paths[i:i + 40]], check=True)
    return True


def build_images(docs: Path, wanted: dict[str, dict]) -> dict:
    """wanted: file -> image dict. Renders only missing/changed ones."""
    mpath = docs / "og" / ".manifest.json"
    old = json.loads(mpath.read_text()) if mpath.is_file() else {}
    new, rendered = {}, []
    titles = {}
    for f, img in sorted(wanted.items()):
        key = hashlib.sha256(f"{RENDER_VERSION}|{img['headline']}|{img['sub']}|{hashlib.sha256(FONT.read_bytes()).hexdigest()[:8]}".encode()).hexdigest()[:16]
        new[f] = key
        dest = docs / f
        if old.get(f) != key or not dest.is_file():
            render_card(img["headline"], img["sub"], dest)
            rendered.append(dest)
            titles[dest] = img["caption"]
    if rendered and not embed_metadata(rendered, titles):
        print("WARNING: exiftool not found, creator/copyright metadata NOT embedded", file=sys.stderr)
    for stale in (docs / "og").glob("*.png") if (docs / "og").is_dir() else []:
        if f"og/{stale.name}" not in wanted:
            stale.unlink()
    mpath.parent.mkdir(parents=True, exist_ok=True)
    mpath.write_text(json.dumps(new, indent=1, sort_keys=True) + "\n")
    print(f"share images: {len(wanted)} wanted, {len(rendered)} rendered")
    return new


# ---------------------------------------------------------------- html

_IMG_META = re.compile(
    r'<meta\b[^>]*(?:property="og:(?:image[^"]*|site_name)"|name="twitter:(?:card|image[^"]*)")[^>]*/?>\s*', re.I)
_LD = re.compile(r'<script type="application/ld\+json">(.*?)</script>', re.S)
_TITLE = re.compile(r"<title>([^<]*)</title>")
_OG_URL = re.compile(r'(<meta\b[^>]*property="og:url"[^>]*/?>)')


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;")


def _meta(attr: str, key: str, content: str) -> str:
    return f'<meta content="{_esc(content)}" {attr}="{key}"/>'


def _webapp_node(html: str) -> dict | None:
    for m in _LD.finditer(html):
        try:
            data = json.loads(m.group(1))
        except Exception:
            continue
        nodes = data.get("@graph", [data]) if isinstance(data, dict) else []
        for n in nodes:
            if n.get("@type") == "WebApplication":
                n = dict(n)
                n.pop("@context", None)
                return n
    return None


def reduce_to_webapp(html: str) -> str:
    """Turn a page's @graph back into the bare WebApplication block (used before cloning home)."""
    node = _webapp_node(html)
    if node is None:
        return html
    for k in ("@id", "isPartOf", "mainEntityOfPage"):
        node.pop(k, None)
    block = json.dumps({"@context": "https://schema.org", **node}, indent=1, ensure_ascii=False)
    done = {"n": 0}

    def sub(m):
        done["n"] += 1
        return f'<script type="application/ld+json">\n{block}\n</script>' if done["n"] == 1 else ""
    return _LD.sub(sub, html)


def ref(i: str) -> dict:
    return {"@id": i}


def graph_for(url: str, spec: dict, title: str, img: dict, webapp: dict | None) -> dict:
    org_id, site_id, page_id, img_id, bc_id = (f"{SITE}/#organization", f"{SITE}/#website",
                                              f"{url}#webpage", f"{url}#primaryimage", f"{url}#breadcrumb")
    img_url = f"{SITE}/{img['file']}"
    org = {"@type": "Organization", "@id": org_id, "name": BRAND, "url": f"{SITE}/",
           "logo": {"@type": "ImageObject", "url": LOGO["url"], "contentUrl": LOGO["url"],
                    "width": LOGO["w"], "height": LOGO["h"], "caption": f"{BRAND} logo"}}
    if SAMEAS:
        org["sameAs"] = SAMEAS
    graph = [
        org,
        {"@type": "WebSite", "@id": site_id, "name": BRAND, "alternateName": ALT_NAME, "url": f"{SITE}/",
         "inLanguage": "en-GB", "publisher": ref(org_id)},
        {"@type": "WebPage", "@id": page_id, "url": url, "name": title, "isPartOf": ref(site_id),
         "inLanguage": "en-GB", "primaryImageOfPage": ref(img_id), "image": ref(img_id)},
        {"@type": "ImageObject", "@id": img_id, "url": img_url, "contentUrl": img_url, "width": IMG_W, "height": IMG_H,
         "caption": img["caption"], "creator": {"@type": "Organization", "name": CREATOR},
         "creditText": CREATOR, "copyrightNotice": f"\u00a9 {CREATOR}"},
    ]
    if spec["crumbs"]:
        items = [("Home", "")] + spec["crumbs"]
        graph[2]["breadcrumb"] = ref(bc_id)
        graph.append({"@type": "BreadcrumbList", "@id": bc_id, "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": n, "item": f"{SITE}/{p}"} for i, (n, p) in enumerate(items)]})
    if webapp:
        webapp = dict(webapp)
        webapp["@id"] = f"{url}#webapp"
        webapp["url"] = url
        webapp["isPartOf"] = ref(site_id)
        graph.append(webapp)
    return {"@context": "https://schema.org", "@graph": graph}


def apply_html(html: str, rel: str, today_year: int) -> tuple[str, dict | None]:
    spec = classify(rel)
    if spec is None:
        return html, None
    url = f"{SITE}/{rel}"
    img = page_image(spec, today_year)
    m = _TITLE.search(html)
    cur = m.group(1) if m else ""
    keep_title = spec["kind"] in ("home", "past")  # home leads with the brand; year titles are already long
    if keep_title:
        base = full = cur
    else:
        base = spec.get("title") or cur
        base = re.sub(r"\s*\|\s*(?:Age Calculator|agecalculator\.com)$", "", base)
        full = base + SUFFIX
        html = _TITLE.sub(lambda _m: f"<title>{full}</title>", html, count=1)
        html = re.sub(r'(<meta content=")[^"]*(" property="og:title"/?>)',
                      lambda mm: mm.group(1) + _esc(base) + mm.group(2), html, count=1)
    webapp = _webapp_node(html)
    if webapp is not None and webapp.get("name") and not keep_title:
        webapp["name"] = base
    data = graph_for(url, spec, base, img, webapp)
    block = json.dumps(data, indent=1, ensure_ascii=False)
    done = {"n": 0}

    def sub(mm):
        done["n"] += 1
        return f'<script type="application/ld+json">\n{block}\n</script>' if done["n"] == 1 else ""
    if _LD.search(html):
        html = _LD.sub(sub, html)
    else:
        html = html.replace("</head>", f'<script type="application/ld+json">\n{block}\n</script></head>', 1)
    html = _IMG_META.sub("", html)
    img_url = f"{SITE}/{img['file']}"
    tags = "".join([
        _meta("property", "og:site_name", BRAND),
        _meta("property", "og:image", img_url),
        _meta("property", "og:image:width", str(IMG_W)),
        _meta("property", "og:image:height", str(IMG_H)),
        _meta("property", "og:image:alt", img["alt"]),
        _meta("name", "twitter:card", "summary_large_image"),
        _meta("name", "twitter:image", img_url),
        _meta("name", "twitter:image:alt", img["alt"]),
    ])
    if _OG_URL.search(html):
        html = _OG_URL.sub(lambda mm: mm.group(1) + tags, html, count=1)
    else:
        html = html.replace("</head>", tags + "</head>", 1)
    return html, img


def update_sitemap(docs: Path, images: dict[str, dict]) -> int:
    sm = docs / "sitemap.xml"
    if not sm.is_file():
        return 0
    text = sm.read_text(encoding="utf-8")
    if "xmlns:image=" not in text:
        text = text.replace('<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
                            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
                            'xmlns:image="http://www.google.com/schemas/image/1.1">', 1)
    text = re.sub(r"<image:image>.*?</image:image>", "", text)
    n = 0

    def add(m):
        nonlocal n
        loc = m.group(2)
        rel = loc[len(SITE) + 1:] if loc.startswith(SITE + "/") else None
        img = images.get(rel) if rel is not None else None
        if not img:
            return m.group(0)
        n += 1
        return f"{m.group(1)}<image:image><image:loc>{SITE}/{img['file']}</image:loc></image:image>{m.group(3)}"
    text = re.sub(r"(<url><loc>([^<]+)</loc>.*?)(</url>)", add, text)
    sm.write_text(text, encoding="utf-8")
    return n


def apply_docs(docs: Path, today: date | None = None) -> None:
    today = today or build_today()
    pages: dict[str, Path] = {}
    for f in docs.rglob("index.html"):
        rel = f.parent.relative_to(docs).as_posix()
        rel = "" if rel == "." else rel + "/"
        pages[rel] = f
    wanted: dict[str, dict] = {}
    results: dict[str, dict] = {}
    for rel, f in sorted(pages.items()):
        html = f.read_text(encoding="utf-8")
        new, img = apply_html(html, rel, today.year)
        if img is None:
            continue
        results[rel] = img
        wanted[img["file"]] = img
        if new != html:
            f.write_text(new, encoding="utf-8")
    build_images(docs, wanted)
    n = update_sitemap(docs, results)
    print(f"seo pass: {len(results)} pages, {n} sitemap image entries")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--docs", type=Path, default=ROOT / "docs")
    ap.add_argument("--today", help="YYYY-MM-DD (defaults to today, Europe/London)")
    a = ap.parse_args(argv)
    apply_docs(a.docs.resolve(), date.fromisoformat(a.today) if a.today else None)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
