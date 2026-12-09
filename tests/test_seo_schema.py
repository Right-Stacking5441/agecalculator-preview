#!/usr/bin/env python3
"""Build check for scripts/seo_schema.py output.

    python3 tests/test_seo_schema.py [docs_dir]      (default: docs/)

Checks every indexable page: title suffix rules, og/twitter image tags, JSON-LD graph
(WebSite name + alternateName, Organization, BreadcrumbList on sub-pages, ImageObject),
that meta and schema agree on the image URL, that the image file exists, is 1200x630 and
under 150KB, carries the Hurrell Capital creator/copyright, that the sitemap lists it, and
that robots.txt does not block /og/. No FAQ, HowTo, rating or Product markup.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import seo_schema as S  # noqa: E402

BANNED = {"FAQPage", "HowTo", "AggregateRating", "Review", "Product", "Question"}


def main() -> int:
    docs = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / "docs"
    issues: list[str] = []
    sitemap = (docs / "sitemap.xml").read_text(encoding="utf-8")
    robots = (docs / "robots.txt").read_text(encoding="utf-8") if (docs / "robots.txt").is_file() else ""
    if re.search(r"(?im)^disallow:\s*/(og|.*\.png)", robots):
        issues.append("robots.txt blocks image paths")
    n = 0
    for f in sorted(docs.rglob("index.html")):
        rel = f.parent.relative_to(docs).as_posix()
        rel = "" if rel == "." else rel + "/"
        spec = S.classify(rel)
        if spec is None:
            continue
        n += 1
        html = f.read_text(encoding="utf-8")
        name = rel or "/"
        title = re.search(r"<title>([^<]*)</title>", html).group(1)
        if spec["kind"] not in ("home", "past") and not title.endswith(S.SUFFIX):
            issues.append(f"{name}: title lacks suffix: {title!r}")
        if "\u2014" in title:
            issues.append(f"{name}: em dash in title")
        if spec["kind"] in ("tool", "born") and len(title) > 66:
            issues.append(f"{name}: title is {len(title)} chars")
        m = re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)
        if not m or len(re.findall(r'application/ld\+json', html)) != 1:
            issues.append(f"{name}: need exactly one JSON-LD block")
            continue
        g = json.loads(m.group(1))["@graph"]
        types = {n_["@type"]: n_ for n_ in g}
        for t in BANNED:
            if t in types:
                issues.append(f"{name}: banned schema type {t}")
        ws = types.get("WebSite", {})
        if ws.get("name") != S.BRAND or ws.get("alternateName") != S.ALT_NAME:
            issues.append(f"{name}: WebSite name/alternateName wrong: {ws.get('name')!r}/{ws.get('alternateName')!r}")
        if spec["crumbs"] and "BreadcrumbList" not in types:
            issues.append(f"{name}: missing BreadcrumbList")
        if spec["kind"] in ("past", "born"):
            items = types["BreadcrumbList"]["itemListElement"]
            if items[-1]["item"] != f"{S.SITE}/{rel}":
                issues.append(f"{name}: breadcrumb last item {items[-1]['item']!r}")
        site_name = re.search(r'<meta content="([^"]*)" property="og:site_name"', html)
        if not site_name or site_name.group(1) != S.BRAND:
            issues.append(f"{name}: og:site_name")
        def meta(attr, key):
            mm = re.search(rf'<meta content="([^"]*)" {attr}="{re.escape(key)}"', html)
            return mm.group(1) if mm else None
        img_url = meta("property", "og:image")
        if not img_url or not img_url.startswith("https://"):
            issues.append(f"{name}: og:image not absolute: {img_url!r}")
            continue
        if meta("property", "og:image:width") != "1200" or meta("property", "og:image:height") != "630":
            issues.append(f"{name}: og:image width/height tags")
        if not meta("property", "og:image:alt"):
            issues.append(f"{name}: og:image:alt missing")
        if meta("name", "twitter:card") != "summary_large_image" or meta("name", "twitter:image") != img_url:
            issues.append(f"{name}: twitter tags disagree")
        if meta("name", "twitter:image:alt") != meta("property", "og:image:alt"):
            issues.append(f"{name}: twitter alt disagrees")
        io = types.get("ImageObject")
        wp = types.get("WebPage", {})
        if not io or io.get("url") != img_url or (io.get("width"), io.get("height")) != (1200, 630) or not io.get("caption"):
            issues.append(f"{name}: ImageObject disagrees with og:image")
        if wp.get("primaryImageOfPage", {}).get("@id") != (io or {}).get("@id"):
            issues.append(f"{name}: WebPage.primaryImageOfPage")
        path = docs / img_url[len(S.SITE) + 1:]
        if not path.is_file():
            issues.append(f"{name}: image file missing {path.name}")
            continue
        if path.stat().st_size > 150_000:
            issues.append(f"{name}: image {path.stat().st_size} bytes")
        from PIL import Image
        if Image.open(path).size != (1200, 630):
            issues.append(f"{name}: image size {Image.open(path).size}")
        if img_url not in sitemap:
            issues.append(f"{name}: image not in sitemap")
        if not re.fullmatch(r"og/[a-z0-9-]+\.png", img_url[len(S.SITE) + 1:]):
            issues.append(f"{name}: image name not descriptive: {img_url}")
    # metadata on every generated image (sampled with exiftool when present)
    et = S._exiftool()
    if et:
        files = sorted((docs / "og").glob("*.png"))
        out = subprocess.run(et + ["-j", "-XMP-dc:Creator", "-XMP-dc:Rights", "-PNG:Copyright"] + [str(p) for p in files],
                             capture_output=True, text=True, check=True).stdout
        for rec in json.loads(out):
            if rec.get("Creator") != S.CREATOR or S.CREATOR not in str(rec.get("Rights")) or S.CREATOR not in str(rec.get("Copyright")):
                issues.append(f"{Path(rec['SourceFile']).name}: creator/copyright metadata missing")
    else:
        print("note: exiftool not found, skipped metadata check")
    if issues:
        print(f"FAIL  seo_schema ({len(issues)} issues, {n} pages)")
        for i in issues[:40]:
            print("  -", i)
        return 1
    print(f"ok    seo_schema: {n} pages, titles, tags, schema, images (1200x630, <150KB, creator/copyright) agree")
    return 0


if __name__ == "__main__":
    sys.exit(main())
