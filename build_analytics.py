"""Build an analytics site/dashboard from the CSVs produced by process_logs.py.

Two modes, selected by config.yml's `mode` key:
- "single": one site, a full year/month drill-down page hierarchy.
- "multi":  many sites (one csv/<site>/ subdir each), one accordion dashboard page.
"""

import argparse
import calendar
import json
import os
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

import yaml
from chameleon import PageTemplateLoader

import report
from report import build_analytics, load_all_csvs


PROJECT_DIR = Path(__file__).parent

# Included in every staleness check below - a change to the report-building
# logic itself must trigger a rebuild, not just new CSVs/templates (bit us
# once already: a filter added to build_multi_site was silently ignored by
# a stale index.html since only csv/template mtimes were compared).
CODE_MTIME = max(Path(__file__).stat().st_mtime, Path(report.__file__).stat().st_mtime)


def _display(path: Path) -> str:
    """Path for print()s - relative to PROJECT_DIR when possible (output_dir
    may be configured outside it, e.g. pointed straight at a live docroot)."""
    try:
        return str(path.relative_to(PROJECT_DIR))
    except ValueError:
        return str(path)


def load_config(config_path: Path) -> dict:
    with open(config_path) as f:
        return yaml.safe_load(f)


def _rel(from_page: str, to_page: str) -> str:
    """Relative URL from one page path to another (both relative to output_dir root)."""
    return os.path.relpath(to_page, Path(from_page).parent).replace(os.sep, "/")


def build_single_site(config: dict) -> None:
    csv_dir = PROJECT_DIR / config["csv_dir"]
    templates_dir = PROJECT_DIR / config["templates_dir"] / "single"
    output_dir = PROJECT_DIR / config["output_dir"]
    base_url = config.get("base_url") or ""
    title = config.get("title") or ""

    all_rows = load_all_csvs(csv_dir)

    by_year: dict[int, list] = defaultdict(list)
    by_month: dict[tuple, list] = defaultdict(list)
    for row in all_rows:
        t = datetime.fromisoformat(row["time"])
        by_year[t.year].append(row)
        by_month[(t.year, t.month)].append(row)

    all_months = sorted(by_month.keys())
    site = base_url.replace("https://", "").replace("http://", "").rstrip("/") or "Analytics"
    templates = PageTemplateLoader(search_path=[str(templates_dir)], default_extension=".pt")

    csv_files = sorted(csv_dir.rglob("*.csv"))
    latest_csv_mtime = max((f.stat().st_mtime for f in csv_files), default=0)
    template_mtime = (templates_dir / "analytics.pt").stat().st_mtime
    latest_source_mtime = max(latest_csv_mtime, template_mtime, CODE_MTIME)

    def write_page(page_path: str, rows: list, nav: dict, period_label: str, always: bool = False):
        out = output_dir / page_path
        if not always and out.exists() and out.stat().st_mtime >= latest_source_mtime:
            return
        report = build_analytics(rows, base_url=base_url)
        page_title = title or f"{site} — {period_label}"
        html = templates["analytics"](
            report=report, title=page_title, json=json, datetime=datetime, nav=nav
        )
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(html)
        print(_display(out))

    all_years = sorted(by_year.keys(), reverse=True)
    year_buttons = [{"label": "All time", "url": "all/"}] + [
        {"label": str(y), "url": f"{y}/"} for y in all_years
    ]

    # Summary — last 30 days
    cutoff = datetime.now() - timedelta(days=30)
    summary_rows = [r for r in all_rows if datetime.fromisoformat(r["time"]) >= cutoff]
    summary_nav = {
        "type": "summary",
        "breadcrumbs": [],
        "years": year_buttons,
    }
    write_page("index.html", summary_rows, summary_nav, "Last 30 days", always=True)

    # All-time page
    all_time_nav = {
        "type": "all-time",
        "breadcrumbs": [{"label": "Summary", "url": "../"}],
        "years": [{"label": str(y), "url": f"../{y}/"} for y in all_years],
    }
    write_page("all/index.html", all_rows, all_time_nav, "All time")

    # Year pages
    for year in sorted(by_year.keys()):
        months_in_year = [(y, m) for y, m in all_months if y == year]
        year_nav = {
            "type": "year",
            "breadcrumbs": [{"label": "Summary", "url": "../"}],
            "years": [
                {"label": str(y), "url": f"../{y}/", "current": y == year} for y in all_years
            ],
            "months": [
                {"label": calendar.month_name[m], "url": f"{m:02d}/"}
                for _, m in sorted(months_in_year, reverse=True)
            ],
        }
        write_page(f"{year}/index.html", by_year[year], year_nav, str(year))

    # Month pages
    for year, month in all_months:
        page = f"{year}/{month:02d}/index.html"
        months_in_year = [(y, m) for y, m in all_months if y == year]
        month_nav = {
            "type": "month",
            "breadcrumbs": [
                {"label": "Summary", "url": _rel(page, "index.html")},
                {"label": str(year), "url": _rel(page, f"{year}/index.html")},
            ],
            "months": [
                {
                    "label": calendar.month_name[m],
                    "url": _rel(page, f"{y}/{m:02d}/index.html"),
                    "current": m == month,
                }
                for y, m in sorted(months_in_year, reverse=True)
            ],
        }
        write_page(page, by_month[(year, month)], month_nav, f"{calendar.month_name[month]} {year}")


def build_multi_site(config: dict) -> None:
    csv_dir = PROJECT_DIR / config["csv_dir"]
    templates_dir = PROJECT_DIR / config["templates_dir"] / "multi"
    output_dir = PROJECT_DIR / config["output_dir"]
    title = config.get("title") or "Site analytics"

    csv_files = sorted(csv_dir.rglob("*.csv"))
    latest_csv_mtime = max((f.stat().st_mtime for f in csv_files), default=0)
    template_mtime = (templates_dir / "analytics.pt").stat().st_mtime
    latest_source_mtime = max(latest_csv_mtime, template_mtime, CODE_MTIME)

    out = output_dir / "index.html"
    if out.exists() and out.stat().st_mtime >= latest_source_mtime:
        print(f"{_display(out)} is up to date")
        return

    sites = []
    for site_dir in sorted(d for d in csv_dir.iterdir() if d.is_dir()):
        rows = load_all_csvs(site_dir)
        base_url = "" if site_dir.name == "default" else f"https://{site_dir.name}"
        report = build_analytics(rows, base_url=base_url, top_n=5)
        if report["total_hits"] == 0:
            continue
        sites.append({"name": site_dir.name, "report": report})

    templates = PageTemplateLoader(search_path=[str(templates_dir)], default_extension=".pt")
    html = templates["analytics"](sites=sites, title=title, json=json, datetime=datetime)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html)
    print(_display(out))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default="config.yml", help="path to config.yml (default: config.yml)")
    args = parser.parse_args()
    config = load_config(Path(args.config))
    mode = config.get("mode", "multi")
    if mode == "single":
        build_single_site(config)
    elif mode == "multi":
        build_multi_site(config)
    else:
        raise ValueError(f"Unknown mode {mode!r} in config.yml (expected 'single' or 'multi')")


if __name__ == "__main__":
    main()
