#!/usr/bin/env python3
"""Build /born-in/YEAR/ pages and the matching /past/YEAR/ cross-links.

Ages are computed from the build date (Europe/London), never hardcoded.
Run standalone against the current docs tree (does not run a full site rebuild):

    python3 scripts/born_in.py

A full scripts/build_copy.py run also calls apply_born_in() from promote_dirs.
"""
from __future__ import annotations

import argparse
import hashlib
import re
import shutil
import sys
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from seo_schema import apply_docs as apply_seo, reduce_to_webapp  # noqa: E402
from promote_dirs import (  # noqa: E402
    CANON,
    YEAR_MIN,
    _replace_head_text,
    prod_url,
    rewrite_html,
)

LONDON = ZoneInfo("Europe/London")
CROSS_PAST = "cross-link-born-in"
CROSS_BORN = "cross-link-past"
ASSET_NAMES = (
    "styles.css",
    "ux.css",
    "card.css",
    "share.css",
    "unslop.css",
    "apple.css",
    "app.js",
    "dates.js",
    "sheet.js",
    "embed.js",
    "share.js",
    "consent.js",
)


def build_today() -> date:
    return datetime.now(LONDON).date()


def born_in_year_max(today: date | None = None) -> int:
    return (today or build_today()).year


def born_in_copy(birth_year: int, today_year: int) -> dict[str, object]:
    """Title, H1, answer and meta description for a born-in page.

    Must stay in lockstep with dates.js AgeMaths.bornInCopy.
    """
    birth_year = int(birth_year)
    today_year = int(today_year)
    out: dict[str, object] = {
        "birthYear": birth_year,
        "todayYear": today_year,
        "younger": None,
        "older": None,
    }
    if birth_year > today_year:
        out["title"] = (
            f"Born in {birth_year}? That year has not started yet in {today_year}"
        )
        out["h1"] = f"Born in {birth_year}? That year has not started yet"
        out["answer"] = (
            f"Someone born in {birth_year} is not born yet in {today_year}."
        )
        out["description"] = out["answer"]
        return out
    if birth_year == today_year:
        out["title"] = f"Born in {birth_year}? You are 0 years old in {today_year}"
        out["h1"] = f"Born in {birth_year}? You are 0 years old"
        out["answer"] = (
            f"Someone born in {birth_year} is 0 years old (under 1) today."
        )
        out["description"] = (
            f"If you were born in {birth_year}, you are 0 years old (under 1) today. "
            "Enter the month and day you were born to see your exact age."
        )
        out["younger"] = 0
        out["older"] = 0
        return out
    older = today_year - birth_year
    younger = older - 1
    out["title"] = (
        f"Born in {birth_year}? You are {younger} or {older} in {today_year}"
    )
    out["h1"] = f"Born in {birth_year}? You are {younger} or {older}"
    out["answer"] = (
        f"Someone born in {birth_year} is {younger} or {older} today. "
        f"They are {older} if their birthday has already happened this year, "
        f"and {younger} if it has not."
    )
    out["description"] = (
        f"If you were born in {birth_year}, you are {younger} or {older} in {today_year}. "
        "Enter the month and day you were born to see your exact age today."
    )
    out["younger"] = younger
    out["older"] = older
    return out


def past_exists(docs: Path, year: int) -> bool:
    return (docs / "past" / str(year) / "index.html").is_file()


def _form_html(year: int) -> str:
    # Day then month, matching the rest of the (UK) site. Year is known from the URL.
    return (
        f'<form autocomplete="on" class="entry" novalidate="">'
        f'<div class="born-md" id="born-md">'
        f'<p class="df-label" id="born-md-label">Month and day you were born</p>'
        f'<div aria-labelledby="born-md-label" class="parts two" role="group">'
        f'<label><span>Day</span><input aria-describedby="born-read" autocomplete="bday-day" '
        f'class="born-d" id="born-d" inputmode="numeric" maxlength="2" placeholder="DD" type="text"/></label>'
        f'<label><span>Month</span><input aria-describedby="born-read" autocomplete="bday-month" '
        f'class="born-m" id="born-m" inputmode="numeric" maxlength="2" placeholder="MM" type="text"/></label>'
        f"</div>"
        f'<p class="readback" id="born-read"></p>'
        f"</div>"
        f"</form>"
    )


def _empty_leaf_html() -> str:
    return (
        '<div class="leaf" data-state="empty" id="leaf">'
        '<div class="leaf-body"><div class="lead">'
        '<p class="ph-msg es-say">Enter the month and day you were born to see your exact age.</p>'
        "</div></div>"
        '<noscript><p class="hint">This calculator needs JavaScript to work the result out. '
        "The method is written out below the tool if you’d rather do it on paper.</p></noscript>"
        "</div>"
    )


def _set_html_attr(html: str, name: str, value: str) -> str:
    def repl(m: re.Match[str]) -> str:
        tag = m.group(0)
        if re.search(rf'\b{name}\s*=', tag):
            return re.sub(
                rf'(\b{name}\s*=\s*)(["\'])[^"\']*\2',
                rf'\1\2{value}\2',
                tag,
                count=1,
            )
        if tag.endswith(">"):
            return tag[:-1] + f' {name}="{value}">'
        return tag

    return re.sub(r"<html\b[^>]*>", repl, html, count=1, flags=re.I)


def _set_body_attr(html: str, name: str, value: str) -> str:
    def repl(m: re.Match[str]) -> str:
        tag = m.group(0)
        if re.search(rf'\b{name}\s*=', tag):
            return re.sub(
                rf'(\b{name}\s*=\s*)(["\'])[^"\']*\2',
                rf'\1\2{value}\2',
                tag,
                count=1,
            )
        if tag.endswith(">"):
            return tag[:-1] + f' {name}="{value}">'
        return tag

    return re.sub(r"<body\b[^>]*>", repl, html, count=1, flags=re.I)


def build_born_in_html(home_html: str, year: int, today: date, docs: Path) -> str:
    copy = born_in_copy(year, today.year)
    html = rewrite_html(reduce_to_webapp(home_html), 2, f"/born-in/{year}/")
    html = _set_html_attr(html, "data-born-in-year", str(year))
    html = _set_html_attr(html, "lang", "en-GB")
    html = _set_body_attr(html, "data-page", "born-in")
    html = re.sub(
        r'(data-tool=")age(")',
        r'\1born-in\2',
        html,
        count=1,
    )
    html = _replace_head_text(
        html,
        str(copy["title"]),
        str(copy["description"]),
        str(copy["h1"]),
        str(copy["answer"]),
        jsonld=True,
    )

    soup = BeautifulSoup(html, "html.parser")
    form = soup.select_one("form.entry")
    if form:
        form.replace_with(BeautifulSoup(_form_html(year), "html.parser"))
    leaf = soup.select_one("#leaf")
    if leaf:
        leaf.replace_with(BeautifulSoup(_empty_leaf_html(), "html.parser"))

    # These pages answer "how old am I now". Drop the cloned "Age on this date"
    # field (it did not drive the result) and keep only the time zone picker.
    on_field = soup.select_one('[data-datefield="on"]')
    if on_field:
        on_field.decompose()
    for btn in soup.select("#on-toggle"):
        btn.string = "Change time zone"
        btn["data-label"] = "Change time zone"
    for hint in soup.select("#leaf noscript p.hint"):
        hint.string = "This calculator needs JavaScript to work the result out."

    for sel in ("details.topic", "section.faq"):
        for el in soup.select(sel):
            el.decompose()
    for script in soup.find_all("script", attrs={"type": "application/ld+json"}):
        if script.string and "FAQPage" in script.string:
            script.decompose()

    content = soup.select_one(".content")
    if content and past_exists(docs, year) and not content.select_one(f".{CROSS_BORN}"):
        note = soup.new_tag("p")
        note["class"] = [CROSS_BORN]
        note.append("See ")
        link = soup.new_tag("a", href=f"../../past/{year}/")
        link.string = f"Age in {year}"
        note.append(link)
        note.append(".")
        related = content.select_one("nav.related")
        if related:
            related.insert_before(note)
        else:
            content.insert(0, note)

    html = str(soup)
    if "\u2014" in html or "\u2013" in html:
        html = html.replace("\u2014", "-").replace("\u2013", "-")
    return html


PAST_CROSS_RE = re.compile(
    r'<div class="content">(?!<p class="' + CROSS_PAST + r'")'
)
PAST_CROSS_SNIPPET = (
    '<div class="content"><p class="' + CROSS_PAST + '">'
    'If you were born in {year} and want your age now, '
    '<a href="../../born-in/{year}/">use this page</a>.</p>'
)


def add_past_cross_link(html: str, year: int) -> str:
    if f'class="{CROSS_PAST}"' in html or f"class='{CROSS_PAST}'" in html:
        return html
    if '<div class="content">' not in html:
        return html
    return html.replace(
        '<div class="content">',
        PAST_CROSS_SNIPPET.format(year=year),
        1,
    )


def patch_past_pages(docs: Path, today: date) -> int:
    """Add the born-in cross-link to matching /past/YEAR/ pages. String-only, no reserialise."""
    max_year = born_in_year_max(today)
    n = 0
    past_root = docs / "past"
    if not past_root.is_dir():
        return 0
    for child in sorted(past_root.iterdir()):
        if not child.is_dir() or not child.name.isdigit():
            continue
        year = int(child.name)
        dest = child / "index.html"
        if not dest.is_file():
            continue
        if year < YEAR_MIN or year > max_year:
            continue
        text = dest.read_text(encoding="utf-8")
        new = add_past_cross_link(text, year)
        if new != text:
            dest.write_text(new, encoding="utf-8")
            n += 1
    print(f"added born-in cross-links on {n} /past/YEAR/ pages")
    return n


def asset_hashes(docs: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    for name in ASSET_NAMES:
        fp = docs / name
        if fp.is_file():
            out[name] = hashlib.sha256(fp.read_bytes()).hexdigest()[:10]
    return out


def cache_bust_files(paths: list[Path], hashes: dict[str, str]) -> int:
    names = "|".join(re.escape(n) for n in hashes)
    pat = re.compile(
        rf"""((?:href|src)=["'])([^"']*?)({names})(?:\?[^"']*)?(["'])"""
    )

    def repl(m: re.Match[str]) -> str:
        left, prefix, name, right = m.group(1), m.group(2), m.group(3), m.group(4)
        full = (prefix or "") + name
        if full.startswith(("http://", "https://", "//")):
            return m.group(0)
        return f"{left}{prefix}{name}?v={hashes[name]}{right}"

    n = 0
    for path in paths:
        text = path.read_text(encoding="utf-8")
        new, k = pat.subn(repl, text)
        if k:
            path.write_text(new, encoding="utf-8")
            n += k
    return n


def write_born_in_pages(docs: Path, today: date | None = None) -> list[Path]:
    today = today or build_today()
    max_year = born_in_year_max(today)
    home = docs / "index.html"
    if not home.is_file():
        raise SystemExit("docs/index.html missing; cannot build born-in pages")
    home_html = home.read_text(encoding="utf-8")
    dest_root = docs / "born-in"
    if dest_root.exists():
        shutil.rmtree(dest_root)
    dest_root.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    hashes = asset_hashes(docs)
    for year in range(YEAR_MIN, max_year + 1):
        html = build_born_in_html(home_html, year, today, docs)
        dest_dir = dest_root / str(year)
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / "index.html"
        dest.write_text(html, encoding="utf-8")
        written.append(dest)
    cache_bust_files(written, hashes)
    print(f"wrote {len(written)} born-in pages /born-in/{YEAR_MIN}/ … /born-in/{max_year}/")
    return written


def add_born_in_sitemap(
    docs: Path,
    today: date | None = None,
    lastmod: str | None = None,
) -> int:
    today = today or build_today()
    max_year = born_in_year_max(today)
    lastmod = lastmod or today.isoformat()
    sitemap = docs / "sitemap.xml"
    if not sitemap.is_file():
        raise SystemExit("docs/sitemap.xml missing")
    text = sitemap.read_text(encoding="utf-8")
    existing: set[str] = set(
        re.findall(r"<loc>([^<]+)</loc>", text)
    )
    additions = []
    for year in range(YEAR_MIN, max_year + 1):
        loc = prod_url(f"/born-in/{year}/")
        if loc in existing:
            # Refresh lastmod for this loc so a January rebuild is dated correctly.
            text = re.sub(
                rf"(<url><loc>{re.escape(loc)}</loc><lastmod>)[^<]*(</lastmod></url>)",
                rf"\g<1>{lastmod}\g<2>",
                text,
                count=1,
            )
            continue
        additions.append(
            f"  <url><loc>{loc}</loc><lastmod>{lastmod}</lastmod></url>"
        )
    if additions:
        if "</urlset>" not in text:
            raise SystemExit("sitemap.xml is missing </urlset>")
        text = text.replace("</urlset>", "\n".join(additions) + "\n</urlset>\n")
        if not text.endswith("\n"):
            text += "\n"
        sitemap.write_text(text, encoding="utf-8")
    else:
        sitemap.write_text(text if text.endswith("\n") else text + "\n", encoding="utf-8")
    count = len(re.findall(r"<url>", sitemap.read_text(encoding="utf-8")))
    print(f"sitemap.xml now has {count} URLs (added {len(additions)} /born-in/YEAR/ locs)")
    return count


def apply_born_in(docs: Path, today: date | None = None) -> list[Path]:
    today = today or build_today()
    written = write_born_in_pages(docs, today)
    patch_past_pages(docs, today)
    add_born_in_sitemap(docs, today)
    # Titles, og/twitter image tags, JSON-LD graph, /og/ share images and sitemap image
    # entries for every page. Images are only re-rendered when their text changes
    # (on 1 January the born-in "17 or 18 in 2026" lines roll forward).
    apply_seo(docs, today)
    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--docs",
        type=Path,
        default=ROOT / "docs",
        help="Site root to write into (default: docs/)",
    )
    parser.add_argument(
        "--today",
        help="Build date YYYY-MM-DD (defaults to today in Europe/London)",
    )
    args = parser.parse_args(argv)
    if args.today:
        today = date.fromisoformat(args.today)
    else:
        today = build_today()
    apply_born_in(args.docs, today)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
