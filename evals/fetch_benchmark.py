"""Download BIRD mini-dev or Spider dev, with a size check first.

  python evals/fetch_benchmark.py bird --check      # report size only
  python evals/fetch_benchmark.py bird              # download if <= --max-mb (default 500)
Refuses to download anything larger than --max-mb.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import httpx

SOURCES = {
    # Official mirrors; verify URLs against the benchmark pages before relying on them.
    "bird": "https://bird-bench.oss-cn-beijing.aliyuncs.com/minidev.zip",
    "spider": "https://drive.usercontent.google.com/download?id=1403EGqzIDoHMdQF4c9Bkyl7dZLZ5Wt6J&export=download&confirm=t",
}


def remote_size(url: str) -> int | None:
    with httpx.Client(follow_redirects=True, timeout=30) as c:
        r = c.head(url)
        if r.status_code >= 400 or "content-length" not in r.headers:
            r = c.get(url, headers={"Range": "bytes=0-0"})
            cr = r.headers.get("content-range", "")
            if "/" in cr and cr.split("/")[-1].isdigit():
                return int(cr.split("/")[-1])
        return int(r.headers["content-length"]) if "content-length" in r.headers and r.status_code < 400 else None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("dataset", choices=SOURCES)
    ap.add_argument("--check", action="store_true", help="only report the size")
    ap.add_argument("--max-mb", type=float, default=500)
    ap.add_argument("--dest", default="data/benchmarks")
    a = ap.parse_args(argv)
    url = SOURCES[a.dataset]
    try:
        size = remote_size(url)
    except Exception as e:
        print(f"size check failed for {url}: {e}")
        return 2
    if size is None:
        print(f"{a.dataset}: server did not report a size; refusing to download blindly")
        return 2
    mb = size / 1e6
    print(f"{a.dataset}: {mb:.1f} MB at {url}")
    if a.check:
        return 0
    if mb > a.max_mb:
        print(f"over the {a.max_mb:.0f} MB limit; not downloading (raise --max-mb to override)")
        return 3
    dest = Path(a.dest) / a.dataset
    dest.mkdir(parents=True, exist_ok=True)
    target = dest / Path(url.split("?")[0]).name if a.dataset == "bird" else dest / "spider.zip"
    with httpx.stream("GET", url, follow_redirects=True, timeout=None) as r, open(target, "wb") as f:
        for chunk in r.iter_bytes():
            f.write(chunk)
    print(f"saved {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
