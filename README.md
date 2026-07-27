# lars-fillmore

Generic, content-unaware analytics for a directory of Apache access logs. Processes
gzipped logs (combined format) into per-site CSVs, then builds either a single-site
drill-down dashboard or a multi-site combined dashboard, depending on `config.yml`.

Only HTML page hits are counted: status 200/304, path ending in `/`, `.html` or
`.htm`. Bots are detected from the user agent and shown as a percentage.

Merges what used to be two separate tools (`lars-analytics` for one site,
`lars-analytics-2` for many) into one codebase with a mode switch, since the log
parsing and report-computation logic was already identical between them.

## Setup

```
python3 -m venv ~/.virtualenvs/lars-analytics
~/.virtualenvs/lars-analytics/bin/pip install -r requirements.txt
```

(The `Makefile` points at this venv — edit `PYTHON` if yours lives elsewhere.)

## Usage

Drop rotated logs named `<site>-access.log-YYYYMMDD.gz` (or `<site>-access.log.N.gz`)
into `apache2/`, then:

```
make logs        # parse logs -> csv/<site>/<logfile>.csv (skips already-processed files)
make analytics   # build the dashboard -> analytics/index.html (+ drill-down pages in single mode)
make all         # both
make serve       # serve the dashboard at http://localhost:8000/
```

Both steps are incremental: a log file is only parsed once (its CSV is kept), and
the dashboard is only rebuilt when the CSVs or template change.

## Configuration (`config.yml`)

| Key | Default | Meaning |
|-----|---------|---------|
| `mode` | | `single` (one site, year/month drill-down) or `multi` (many sites, one combined dashboard) |
| `logs_dir` | `apache2` | directory of gzipped access logs |
| `pattern` | `*-access.log*.gz` | glob for log files (excludes error logs); single-site configs narrow this to one site, e.g. `"tree.bennuttall.com-access*"` |
| `csv_dir` | `csv` | intermediate CSVs, one subdirectory per site (even in single mode, since the site is always derived from the log filename) |
| `templates_dir` | `templates` | contains `single/analytics.pt` and `multi/analytics.pt` — the mode selects which one is used |
| `output_dir` | `analytics` | generated site |
| `title` | | multi: dashboard heading; single: optional override of the default `"{site} — {period}"` page title |
| `base_url` | | single-site only; multi mode derives each site's URL from its `csv/<site>/` subdirectory name |

The site name is taken from each log's filename (everything before `-access`).

## Output

**Multi mode**: one page with a total-hits-per-site bar chart at the top, then a
collapsed section per site: total hits, bot %, unique IPs, date range, a
hits-by-day chart, and the top 5 pages. Sites with zero hits are excluded. A site
named `default` (hits to the server's bare IP rather than a domain name) is shown
without a visit link, since it has no real domain.

**Single mode**: a summary page (last 30 days), plus `all/`, `{year}/`, and
`{year}/{month}/` drill-down pages, each with breadcrumb/prev-next nav: total
hits, bot %, unique IPs, date range, hits-by-month and hits-by-day charts, top 20
pages, top 20 referring sites, and a user-agent breakdown chart.
