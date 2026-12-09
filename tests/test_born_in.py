#!/usr/bin/env python3
"""Checks for /born-in/YEAR/ pages and the /past/YEAR/ cross-link."""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from born_in import YEAR_MIN, born_in_copy, born_in_year_max  # noqa: E402

DOCS = ROOT / "docs"
EM = "\u2014"
EN = "\u2013"
# The range at the time of this feature (4 Dec 2026). The generator uses the
# current year at build time, so tests pin the expected pages to 1960-2026
# when run in 2026, and follow born_in_year_max() otherwise.
SAMPLES = (1960, 2008, 2025, 2026)


def _soup_text(html: str, sel: str) -> str | None:
    from bs4 import BeautifulSoup
    el = BeautifulSoup(html, "html.parser").select_one(sel)
    return el.get_text(" ", strip=True) if el else None


def _attr(html: str, pattern: str) -> str | None:
    m = re.search(pattern, html)
    return m.group(1) if m else None


def main() -> int:
    issues: list[str] = []
    today_year = born_in_year_max()
    expected_n = today_year - YEAR_MIN + 1

    copy_2008 = born_in_copy(2008, 2026)
    if copy_2008["title"] != "Born in 2008? You are 17 or 18 in 2026":
        issues.append(f"python copy title: {copy_2008['title']!r}")
    if copy_2008["h1"] != "Born in 2008? You are 17 or 18":
        issues.append(f"python copy h1: {copy_2008['h1']!r}")
    want_ans = (
        "Someone born in 2008 is 17 or 18 today. They are 18 if their birthday "
        "has already happened this year, and 17 if it has not."
    )
    if copy_2008["answer"] != want_ans:
        issues.append(f"python copy answer: {copy_2008['answer']!r}")
    if "or -1" in str(born_in_copy(2026, 2026)["answer"]):
        issues.append("current-year copy contains 'or -1'")
    z1 = born_in_copy(2025, 2026)
    if z1["h1"] != "Born in 2025? You are 0 or 1":
        issues.append(f"2025 copy: {z1['h1']!r}")

    years = sorted(
        int(p.name)
        for p in (DOCS / "born-in").iterdir()
        if p.is_dir() and p.name.isdigit() and (p / "index.html").is_file()
    )
    if not years:
        issues.append("no /born-in/YEAR/ pages found")
    else:
        if years[0] != YEAR_MIN or years[-1] != today_year:
            issues.append(f"born-in range is {years[0]}-{years[-1]}, expected {YEAR_MIN}-{today_year}")
        if len(years) != expected_n:
            issues.append(f"born-in count is {len(years)}, expected {expected_n}")

    sitemap = (DOCS / "sitemap.xml").read_text(encoding="utf-8")
    if EM in sitemap or EN in sitemap:
        issues.append("sitemap has an en or em dash")
    born_locs = re.findall(r"<loc>(https://agecalculator\.com/born-in/\d{4}/)</loc>", sitemap)
    if len(born_locs) != expected_n:
        issues.append(f"sitemap has {len(born_locs)} born-in locs, expected {expected_n}")
    total = len(re.findall(r"<url>", sitemap))
    # 13 core + 67 past (1960-2026) + born-in pages
    past_n = 2026 - 1960 + 1
    want_total = 13 + past_n + expected_n
    if total != want_total:
        issues.append(f"sitemap has {total} URLs, expected {want_total}")

    check_years = [y for y in SAMPLES if YEAR_MIN <= y <= today_year]
    for year in check_years:
        path = DOCS / "born-in" / str(year) / "index.html"
        if not path.is_file():
            issues.append(f"missing {path.relative_to(DOCS)}")
            continue
        html = path.read_text(encoding="utf-8")
        if EM in html or EN in html:
            issues.append(f"born-in/{year}/ has an en or em dash")
        copy = born_in_copy(year, today_year)
        title = _attr(html, r"<title>([^<]*)</title>")
        h1 = _soup_text(html, "h1")
        lede = _soup_text(html, ".lede")
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(html, "html.parser")
        can_el = soup.find("link", rel="canonical")
        can = can_el["href"] if can_el and can_el.has_attr("href") else None
        og_el = soup.find("meta", property="og:url")
        og = og_el["content"] if og_el and og_el.has_attr("content") else None
        want_can = f"https://agecalculator.com/born-in/{year}/"
        if title != copy["title"] + " | Age Calculator":
            issues.append(f"born-in/{year}/ title {title!r}")
        if h1 != copy["h1"]:
            issues.append(f"born-in/{year}/ h1 {h1!r}")
        if lede != copy["answer"]:
            issues.append(f"born-in/{year}/ answer {lede!r}")
        if can != want_can:
            issues.append(f"born-in/{year}/ canonical {can!r}")
        if og != want_can:
            issues.append(f"born-in/{year}/ og:url {og!r}")
        if f'data-born-in-year="{year}"' not in html:
            issues.append(f"born-in/{year}/ missing data-born-in-year")
        if 'data-tool="born-in"' not in html:
            issues.append(f"born-in/{year}/ missing data-tool=born-in")
        past = DOCS / "past" / str(year) / "index.html"
        if past.is_file():
            if f'href="../../past/{year}/"' not in html or f"Age in {year}" not in html:
                issues.append(f"born-in/{year}/ missing Age in {year} link")
        if "or -1" in html:
            issues.append(f"born-in/{year}/ contains 'or -1'")
        if 'data-datefield="on"' in html or "Age on this date" in html:
            issues.append(f"born-in/{year}/ still has the Age on this date field")
        if "method is written out below" in html:
            issues.append(f"born-in/{year}/ noscript still claims a method below the tool")
        if "This calculator needs JavaScript to work the result out." not in html:
            issues.append(f"born-in/{year}/ missing the corrected noscript line")

        past_html = past.read_text(encoding="utf-8") if past.is_file() else ""
        if past.is_file():
            if EM in past_html or EN in past_html:
                issues.append(f"past/{year}/ has an en or em dash")
            if f"If you were born in {year} and want your age now" not in past_html:
                issues.append(f"past/{year}/ missing born-in cross-link sentence")
            if f'href="../../born-in/{year}/"' not in past_html:
                issues.append(f"past/{year}/ missing born-in href")

    if issues:
        print("FAIL")
        for i in issues:
            print(" -", i)
        return 1
    print(f"ok    born-in pages {YEAR_MIN}-{today_year} ({expected_n}), sitemap {want_total} URLs")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
