"""Process Apache access logs (combined format) into per-site CSVs of HTML hits.

Gzipped, rotated logs are parsed once and cached. Files matched by `live_pattern` (e.g. the
live access log, or a rotated-but-not-yet-gzipped log) are reprocessed on every run.

The site is derived from the log filename: <site>-access.log-YYYYMMDD.gz
"""

import argparse
import csv
import gzip
import io
import warnings
from pathlib import Path

import yaml
from lars.apache import ApacheSource, ApacheWarning

from ua import parse_ua


# Workaround: lars bug; User-Agent instead of User-agent
COMBINED = '%h %l %u %t "%r" %>s %b "%{Referer}i" "%{User-Agent}i"'

warnings.filterwarnings("ignore", category=ApacheWarning)

PROJECT_DIR = Path(__file__).parent


def load_config(config_path: Path) -> dict:
    with open(config_path) as f:
        return yaml.safe_load(f)


def site_name(log_file: Path) -> str:
    return log_file.name.split("-access")[0]


def get_csv_path(log_file: Path, csv_dir: Path) -> Path:
    return csv_dir / site_name(log_file) / (log_file.name + ".csv")


def is_html(path: str) -> bool:
    p = path.lower()
    return p.endswith("/") or p.endswith(".html") or p.endswith(".htm")


def normalise_path(path: str) -> str:
    while "//" in path:
        path = path.replace("//", "/")
    p = path.lower()
    if p.endswith("/index.html") or p.endswith("/index.htm"):
        return path[: path.rfind("/") + 1]
    return path


def referer_domain(referer_url) -> str:
    if not referer_url or not referer_url.netloc:
        return ""
    domain = referer_url.netloc.lstrip("www.").lower()
    return domain.split(":")[0]


def is_processed(log_file: Path, csv_dir: Path) -> bool:
    return get_csv_path(log_file, csv_dir).exists()


def open_log(log_file: Path):
    if log_file.suffix == ".gz":
        return io.TextIOWrapper(gzip.open(log_file, "rb"), encoding="ascii")
    return open(log_file, encoding="ascii")


def process_log_file(log_file: Path, csv_dir: Path) -> int:
    csv_path = get_csv_path(log_file, csv_dir)
    csv_path.parent.mkdir(parents=True, exist_ok=True)

    rows = []
    with open_log(log_file) as logf:
        with ApacheSource(logf, COMBINED) as src:
            for row in src:
                if (
                    row.status in (200, 304)
                    and row.request is not None
                    and row.request.url is not None
                    and is_html(row.request.url.path_str)
                ):
                    ua_name, is_bot = parse_ua(row.req_User_Agent)
                    rows.append(
                        [
                            row.time,
                            row.remote_host,
                            normalise_path(row.request.url.path_str),
                            ua_name,
                            is_bot,
                            referer_domain(row.req_Referer),
                        ]
                    )

    with open(csv_path, "w", newline="") as csvf:
        writer = csv.writer(csvf)
        writer.writerow(["time", "remote_host", "path", "ua", "is_bot", "referer"])
        writer.writerows(rows)

    return len(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default="config.yml", help="path to config.yml (default: config.yml)")
    args = parser.parse_args()
    config = load_config(Path(args.config))
    logs_dir = PROJECT_DIR / config["logs_dir"]
    csv_dir = PROJECT_DIR / config["csv_dir"]
    pattern = config.get("pattern") or "*.gz"
    live_pattern = config.get("live_pattern")

    gz_files = sorted(logs_dir.rglob(pattern)) if logs_dir.is_dir() else [logs_dir]
    for f in gz_files:
        if not is_processed(f, csv_dir):
            print(f"Processing {f.name}")
            n = process_log_file(f, csv_dir)
            print(f"  {n:,} rows -> {get_csv_path(f, csv_dir).relative_to(PROJECT_DIR)}")

    live_files = []
    if live_pattern and logs_dir.is_dir():
        live_files = sorted(f for f in logs_dir.rglob(live_pattern) if not f.name.endswith(".gz"))
    for f in live_files:
        print(f"Processing {f.name} (live)")
        n = process_log_file(f, csv_dir)
        print(f"  {n:,} rows -> {get_csv_path(f, csv_dir).relative_to(PROJECT_DIR)}")


if __name__ == "__main__":
    main()
