"""Process gzipped Apache access logs (combined format) into per-site CSVs of HTML hits.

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


def site_name(gz_file: Path) -> str:
    return gz_file.name.split("-access")[0]


def get_csv_path(gz_file: Path, csv_dir: Path) -> Path:
    return csv_dir / site_name(gz_file) / (gz_file.name + ".csv")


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


def is_processed(gz_file: Path, csv_dir: Path) -> bool:
    return get_csv_path(gz_file, csv_dir).exists()


def process_log_file(gz_file: Path, csv_dir: Path) -> int:
    csv_path = get_csv_path(gz_file, csv_dir)
    csv_path.parent.mkdir(parents=True, exist_ok=True)

    rows = []
    with io.TextIOWrapper(gzip.open(gz_file, "rb"), encoding="ascii") as logf:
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

    gz_files = sorted(logs_dir.rglob(pattern)) if logs_dir.is_dir() else [logs_dir]
    for f in gz_files:
        if not is_processed(f, csv_dir):
            print(f"Processing {f.name}")
            n = process_log_file(f, csv_dir)
            print(f"  {n:,} rows -> {get_csv_path(f, csv_dir).relative_to(PROJECT_DIR)}")


if __name__ == "__main__":
    main()
