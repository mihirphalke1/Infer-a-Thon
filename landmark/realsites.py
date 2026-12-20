"""Landmark on popular websites, with every flag looked at by a person.

There are two lists. We used the tuning sites to find false alarms and fix the rules that raised them.
The held-out sites were checked once, after those fixes, and every flag was looked at on the live site.
Only the held-out results are reported as Landmark's false-alarm rate.

    python -m landmark.realsites                  check the held-out sites again and compare with the review
    python -m landmark.realsites --sites tuning   the same for the tuning sites
    python -m landmark.realsites --record FILE    also save the new flags, to review them by hand

Websites change, so a rerun can find flags the review hasn't seen; they are shown as "not reviewed".
SIE is not used, so this costs no credits. Copies of the sites are never saved, only the flags.
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

RESULTS = Path(__file__).resolve().parent.parent / "evaluation" / "real-sites.json"

TUNING = [
    "https://www.apple.com", "https://www.microsoft.com", "https://www.nytimes.com", "https://www.theguardian.com",
    "https://www.airbnb.com", "https://www.booking.com", "https://open.spotify.com", "https://www.netflix.com",
    "https://www.shopify.com", "https://www.notion.so", "https://www.figma.com", "https://www.mozilla.org",
    "https://www.python.org", "https://www.nasa.gov", "https://www.who.int", "https://www.ikea.com",
    "https://www.etsy.com", "https://www.reddit.com", "https://medium.com", "https://edition.cnn.com",
    "https://www.zomato.com", "https://www.flipkart.com", "https://vercel.com", "https://linear.app",
]

HELD_OUT = [
    "https://www.adobe.com", "https://www.dropbox.com", "https://slack.com", "https://wordpress.org",
    "https://www.cloudflare.com", "https://www.ted.com", "https://www.npr.org", "https://www.un.org",
    "https://www.harvard.edu", "https://www.mit.edu", "https://www.coursera.org", "https://www.khanacademy.org",
    "https://www.duolingo.com", "https://www.paypal.com", "https://www.atlassian.com", "https://www.hubspot.com",
    "https://www.zoom.com", "https://www.samsung.com", "https://www.uber.com", "https://www.india.gov.in",
    "https://about.gitlab.com", "https://www.docker.com", "https://www.nationalgeographic.com",
    "https://www.theverge.com", "https://www.nhs.uk",
]


def _where(text):
    return " ".join((text or "").split())[:160]


def summarize(sites):
    """The counts of the reviewed flags: real problems, false alarms, unsure, and sites checked or blocked."""
    checked = [site for site in sites if site["status"] == "reported"]
    flags = [flag for site in checked for flag in site["flags"]]
    count = lambda verdict: sum(flag.get("verdict") == verdict for flag in flags)
    blocked = sum(site["status"] == "blocked" for site in sites)
    return {"sites": len(sites), "checked": len(checked), "blocked": blocked, "failed": len(sites) - len(checked) - blocked,
            "clean": sum(not site["flags"] for site in checked), "flags": len(flags),
            "real": count("real"), "falseAlarms": count("false alarm"), "unsure": count("unsure")}


def load():
    """The saved review of the held-out sites, with its summary, or None before there is one."""
    if not RESULTS.exists():
        return None
    data = json.loads(RESULTS.read_text())
    return {**data, "summary": summarize(data["sites"])}


def check(url):
    """Landmark's flags on one live page, the way the command line finds them, without SIE."""
    with tempfile.TemporaryDirectory() as folder:
        output = Path(folder) / "result.json"
        environment = {**os.environ, "SIE_API_KEY": ""}
        try:
            done = subprocess.run([sys.executable, "-m", "landmark.cli", "check", url, "--fail-on", "none", "--json", str(output)],
                           env=environment, capture_output=True, text=True, timeout=300, check=False)
        except subprocess.TimeoutExpired:
            return {"url": url, "status": "failed", "reason": "Landmark took longer than five minutes.", "flags": []}
        if not output.exists():
            return {"url": url, "status": "failed", "reason": "Landmark wrote no result.", "flags": []}
        data = json.loads(output.read_text())
    page = (data.get("pages") or [{}])[0]
    if page.get("status") not in ("reported", "clean"):
        # The command line prints why: "could not be checked (www.example.com checks that visitors aren't robots…)".
        said = next((line.split("could not be checked (", 1)[1].rstrip(")") for line in (done.stdout + done.stderr).splitlines()
                     if "could not be checked (" in line), "")
        refused = any(word in said for word in ("refused", "robots", "error 403"))
        return {"url": url, "status": "blocked" if refused else "not checked", "reason": said.split(". Landmark doesn")[0].split(" Landmark doesn")[0],
                "flags": []}
    flags = [{"kind": item["finding"]["kind"], "title": item["finding"]["title"],
              "where": _where(item["finding"].get("where")), "detail": item["finding"].get("detail") or ""}
             for item in data.get("results", [])]
    return {"url": url, "status": "reported", "reason": "", "flags": flags}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--sites", choices=["held-out", "tuning"], default="held-out")
    parser.add_argument("--record", type=Path, help="save the new flags as JSON, to review them by hand")
    args = parser.parse_args(argv)
    saved = load() if args.sites == "held-out" else None
    review = {(site["url"], flag["kind"], flag["where"]): flag.get("verdict")
              for site in (saved or {}).get("sites", []) for flag in site["flags"]}
    sites = []
    for url in (HELD_OUT if args.sites == "held-out" else TUNING):
        site = check(url)
        sites.append(site)
        if site["status"] != "reported":
            print(f"{url}: not checked. {site['reason']}")
            continue
        verdicts = [review.get((url, flag["kind"], flag["where"]), "not reviewed") for flag in site["flags"]]
        tally = ", ".join(f"{verdicts.count(name)} {name}" for name in ("real", "false alarm", "unsure", "not reviewed")
                          if verdicts.count(name))
        print(f"{url}: {len(site['flags'])} flags" + (f" ({tally})" if tally else ""))
        for flag, verdict in zip(site["flags"], verdicts):
            print(f"    [{verdict}] {flag['title']}: {flag['where'][:90]}")
    if args.record:
        args.record.write_text(json.dumps({"checkedOn": date.today().isoformat(), "sites": sites}, indent=1,
                                          ensure_ascii=False))
        print(f"Saved the flags to {args.record}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
