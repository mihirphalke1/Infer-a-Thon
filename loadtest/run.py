"""Load test for the hosted service: how many pages a minute, and how long each one waits.

    python loadtest/run.py --api http://127.0.0.1:8080 --key lm_... --jobs 40 --concurrency 8

It sends whole-page checks (the HTML pages in benchmark/pages), polls until each is done
and prints throughput and latency. Run it against 1, 2 and 4 workers to see how the
service scales. Standard library only.
"""

import argparse
import json
from pathlib import Path
import statistics
import threading
import time
import urllib.request

PAGES = Path(__file__).resolve().parents[1] / "benchmark" / "pages"


def _call(api, key, method, path, body=None):
    request = urllib.request.Request(api + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.loads(response.read())


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--api", required=True)
    parser.add_argument("--key", required=True)
    parser.add_argument("--jobs", type=int, default=40)
    parser.add_argument("--concurrency", type=int, default=8, help="clients sending at the same time")
    arguments = parser.parse_args()
    pages = [(path.name, path.read_text()) for path in sorted(PAGES.glob("*.html"))]
    latencies, failures, lock = [], [], threading.Lock()
    counter = iter(range(arguments.jobs))

    def client():
        for number in counter:
            name, html = pages[number % len(pages)]
            started = time.monotonic()
            try:
                job = _call(arguments.api, arguments.key, "POST", "/v1/checks", {"html": html, "filename": name})["id"]
                while True:
                    state = _call(arguments.api, arguments.key, "GET", f"/v1/checks/{job}")
                    if state["status"] in ("done", "failed"):
                        break
                    time.sleep(0.25)
                with lock:
                    (latencies if state["status"] == "done" else failures).append(time.monotonic() - started)
            except Exception as exc:  # count it and go on
                with lock:
                    failures.append(str(exc))

    began = time.monotonic()
    threads = [threading.Thread(target=client) for _ in range(arguments.concurrency)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    wall = time.monotonic() - began
    ordered = sorted(latencies)
    result = {"jobs": arguments.jobs, "done": len(latencies), "failed": len(failures), "seconds": round(wall, 1),
              "pagesPerMinute": round(len(latencies) / wall * 60, 1),
              "medianSeconds": round(statistics.median(ordered), 2) if ordered else None,
              "p95Seconds": round(ordered[max(0, int(len(ordered) * 0.95) - 1)], 2) if ordered else None}
    print(json.dumps(result))


if __name__ == "__main__":
    main()
