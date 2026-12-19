"""``landmark check``: the accessibility check to run before every release.

    landmark check site/                      every .html file in a folder (a static build)
    landmark check index.html about.html      single files
    landmark check https://example.com        a public page, in the sandbox, report only
    landmark check --local http://localhost:4173 --crawl 20
                                              your own app's preview server, and the pages it links to

Outputs: a summary in the terminal, and on request ``--json``, ``--sarif`` (GitHub code
scanning), ``--markdown`` (a pull request comment) and ``--suggestions`` (exact line edits a
reviewer can accept). ``--baseline`` keeps the problems you already know about out of the
way, so only new ones fail the build.
"""

import argparse
from difflib import SequenceMatcher
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from urllib.parse import urljoin, urlsplit

from . import __version__, priority
from .rules import RULES

SKIP_FOLDERS = {"node_modules", ".git", ".venv", "venv", "__pycache__", ".landmark"}
LEVELS = {"blocking": 3, "serious": 2, "any": 0, "none": None}
REPOSITORY = "https://github.com/mihirphalke1/Infer-a-Thon"


def _workflow(directory):
    from .library import Library
    from .storage import RunStore
    from .workflow import Workflow, load_cases
    from . import paths

    return Workflow(RunStore(directory), load_cases(paths.ROOT / "cases"), library=Library(directory))


def _html_files(targets):
    for target in targets:
        path = Path(target)
        if path.is_dir():
            for found in sorted(path.rglob("*.htm*")):
                if found.suffix.lower() in (".html", ".htm") and not SKIP_FOLDERS & set(found.parts):
                    yield found
        elif path.is_file():
            yield path


def _links(html, base, limit):
    """Same-site pages the first page links to, for --crawl."""
    origin = urlsplit(base)
    found = []
    for href in re.findall(r"""<a\b[^>]*\bhref\s*=\s*["']([^"'#]+)""", html, re.I):
        address = urljoin(base, href.strip())
        parts = urlsplit(address)
        if (parts.scheme, parts.netloc) != (origin.scheme, origin.netloc) or re.search(r"\.(pdf|zip|png|jpe?g|svg|xml)$", parts.path, re.I):
            continue
        address = address.split("#")[0]
        if address not in found and address.rstrip("/") != base.rstrip("/"):
            found.append(address)
        if len(found) >= limit:
            break
    return found


def fingerprint(page, finding):
    """Stable across runs: the page, the kind of problem and the element, not its wording."""
    where = re.sub(r'\s(style|data-[\w-]+)="[^"]*"', "", finding.get("where") or "")
    return sha256(f"{page}\n{finding['kind']}\n{where}\n{finding['key'].split(':')[0]}".encode()).hexdigest()[:20]


def _line_of(source, snippet):
    """The line a finding's element starts on, or None when it can't be found for certain."""
    if not source or not snippet:
        return None
    at = source.find(snippet)
    if at == -1:
        tag = re.match(r"<([\w-]+)", snippet)
        attributes = re.findall(r'\s([\w:-]+)="([^"]*)"', snippet)
        if not tag:
            return None
        for match in re.finditer(rf"<{tag[1]}\b[^>]*>", source, re.I):
            if all(f'{name}="{value}"' in match[0] or f"{name}='{value}'" in match[0] for name, value in attributes[:3]):
                at = match.start()
                break
    return source.count("\n", 0, at) + 1 if at != -1 else None


def _source_line(finding):
    """file:line from Landmark's Vite plugin (data-lm-src), when the app was built with it."""
    match = re.search(r'data-lm-src="([^":]+):(\d+)', finding.get("where") or "")
    return (match[1], int(match[2])) if match else None


def line_suggestions(original, patched):
    """Replacements a reviewer can accept one by one: (first line, last line, new lines)."""
    before, after = original.splitlines(), patched.splitlines()
    found = []
    for tag, first, last, start, end in SequenceMatcher(a=before, b=after, autojunk=False).get_opcodes():
        if tag == "replace":
            found.append((first + 1, last, after[start:end]))
    return found


def _ready(run):
    return {finding["key"]: finding["suggestion"]["value"] for finding in run.get("findings") or []
            if (finding.get("suggestion") or {}).get("canApply") and finding["suggestion"].get("value")
            and not finding["suggestion"].get("needsInput") and not finding["suggestion"].get("check")}


def check(arguments, out=sys.stdout):
    workdir = tempfile.mkdtemp(prefix="landmark-check-")
    workflow = _workflow(workdir)
    pages = []
    for target in arguments.targets:
        # A wrong folder must not pass as "0 problems": in CI that is a green tick for nothing checked.
        if re.match(r"https?://", target):
            continue
        if not Path(target).exists():
            sys.exit(f"{target} doesn’t exist. Point Landmark at a folder of HTML pages or an .html file.")
        if Path(target).is_dir() and not any(True for _ in _html_files([target])):
            sys.exit(f"No HTML files found in {target}. Point Landmark at the folder with your pages. "
                     "For a React or Vue app, check the running site instead, such as "
                     "landmark check http://localhost:4173 --local after npm run preview.")
    files = list(_html_files([target for target in arguments.targets if not re.match(r"https?://", target)]))
    for path in files:
        html = path.read_text(encoding="utf-8", errors="replace")
        name = re.sub(r"[^\w .-]", "-", path.name)
        try:
            case, run = workflow.check_page({"title": path.stem[:120] or "page", "filename": name, "html": html})
        except Exception as exc:  # one broken file never stops the rest
            print(f"  {path}: could not be checked ({exc})", file=sys.stderr)
            continue
        entry = {"page": str(path), "file": str(path), "source": html, "run": run}
        if (arguments.suggestions or arguments.github_review) and run["status"] in ("proposed", "blocked") and not run.get("reportOnly"):
            choices = _ready(run)
            fixed = run
            if choices:
                try:
                    fixed = workflow.apply_suggestions(run["id"], choices)
                except Exception:
                    fixed = run
            proposal = workflow.store.get(fixed["id"])[1]
            if proposal and proposal.get("patched"):
                entry["edits"] = line_suggestions(html, proposal["patched"])
                # The problems the suggestion really fixes: certain fixes, and suggestions the browser accepted.
                entry["fixed"] = {finding["key"] for finding in fixed.get("findings") or []
                                  if (finding.get("fix") or "accepted" in finding) and not finding.get("skipped")}
        pages.append(entry)
        print(f"  checked {path}: {len(run.get('findings') or [])} problems", file=sys.stderr)
    urls = [target for target in arguments.targets if re.match(r"https?://", target)]
    from . import sandbox
    for address in urls:
        parts = urlsplit(address)
        local = parts.hostname in ("localhost", "127.0.0.1")
        if local and not arguments.local:
            sys.exit(f"{address} is on this computer. Add --local to check your own preview server.")
        hosts = (f"{parts.hostname}:{parts.port}",) if local else ()
        queue, done = [address], 0
        while queue and done <= arguments.crawl:
            current = queue.pop(0)
            try:
                fetched = sandbox.fetch(current, test_hosts=hosts)
                case = workflow.library.add_site(fetched["html"], url=fetched["url"], title=fetched["title"])
                run = workflow._scan(case, {}, observed=fetched.get("observed"))
            except Exception as exc:
                print(f"  {current}: could not be checked ({exc})", file=sys.stderr)
                done += 1
                continue
            if done == 0 and arguments.crawl:
                queue.extend(_links(fetched["html"], fetched["url"], arguments.crawl))
            done += 1
            pages.append({"page": current, "file": None, "source": None, "run": run})
            print(f"  checked {current}: {len(run.get('findings') or [])} problems", file=sys.stderr)

    known = set()
    if arguments.baseline and Path(arguments.baseline).is_file() and not arguments.update_baseline:
        known = set(json.loads(Path(arguments.baseline).read_text()).get("known", []))
    results = []
    for entry in pages:
        for finding in entry["run"].get("findings") or []:
            mark = fingerprint(entry["page"], finding)
            traced = _source_line(finding)
            results.append({"page": entry["page"], "finding": finding, "fingerprint": mark, "new": mark not in known,
                            "fixed": finding["key"] in entry.get("fixed", ()),
                            "file": traced[0] if traced else entry["file"],
                            "line": traced[1] if traced else _line_of(entry["source"], finding.get("where"))})
    if arguments.baseline and arguments.update_baseline:
        Path(arguments.baseline).write_text(json.dumps({"tool": f"landmark {__version__}",
                                                        "known": sorted({item["fingerprint"] for item in results})}, indent=1) + "\n")
        print(f"Saved {len(results)} known problems to {arguments.baseline}.", file=out)
    new = [item for item in results if item["new"]]
    threshold = LEVELS[arguments.fail_on]
    failing = [item for item in new if threshold is not None and priority.SEVERITY.get(item["finding"]["kind"], 1) >= threshold]

    _summary(pages, results, new, failing, arguments, out)
    if arguments.json:
        Path(arguments.json).write_text(json.dumps({"tool": f"landmark {__version__}", "pages": [
            {"page": entry["page"], "status": entry["run"]["status"], "priority": entry["run"].get("priority"),
             "behaviour": entry["run"].get("behaviour"), "truth": entry["run"].get("truth"), "widgets": entry["run"].get("widgets")}
            for entry in pages], "results": [{**{key: value for key, value in item.items() if key != "finding"},
                                              "finding": _plain(item["finding"])} for item in results]}, indent=1))
    if arguments.sarif:
        Path(arguments.sarif).write_text(json.dumps(sarif(results), indent=1))
    edits = [{"file": entry["file"], "start": start, "end": end, "lines": lines}
             for entry in pages for start, end, lines in entry.get("edits") or []]
    if arguments.markdown:
        Path(arguments.markdown).write_text(markdown(pages, results, new, failing, arguments, edits))
    if arguments.suggestions:
        Path(arguments.suggestions).write_text(json.dumps(edits, indent=1))
    if arguments.github_review:
        from . import github
        try:
            posted = github.review(markdown(pages, results, new, failing, arguments, edits), edits, results)
            print(f"Posted a review with {posted} suggested fix{'es' if posted != 1 else ''}.", file=out)
        except (github.GitHubError, OSError) as exc:
            print(f"Could not post the review: {exc}", file=sys.stderr)
    return 1 if failing else 0


def _plain(finding):
    """A finding without bulky evidence such as pictures."""
    evidence = {key: value for key, value in (finding.get("evidence") or {}).items() if key != "picture"}
    return {**{key: value for key, value in finding.items() if key != "evidence"}, **({"evidence": evidence} if evidence else {})}


def _summary(pages, results, new, failing, arguments, out):
    counts = {}
    for item in results:
        counts[item["finding"]["title"]] = counts.get(item["finding"]["title"], 0) + 1
    print(f"\nLandmark {__version__} checked {len(pages)} page{'s' if len(pages) != 1 else ''} and found "
          f"{len(results)} problem{'s' if len(results) != 1 else ''}"
          + (f", {len(new)} new since the baseline" if arguments.baseline and not arguments.update_baseline else "") + ".", file=out)
    for title, count in sorted(counts.items(), key=lambda pair: -pair[1])[:15]:
        print(f"  {count:4}  {title}", file=out)
    for entry in pages:
        first = (entry["run"].get("priority") or {}).get("first") or []
        if first:
            by_key = {finding["key"]: finding for finding in entry["run"]["findings"]}
            print(f"\nFix first on {entry['page']}:", file=out)
            for item in first[:3]:
                finding = by_key[item["key"]]
                print(f"  [{item['journey']}] {finding['title']}: {(finding.get('where') or '')[:70]}", file=out)
    if failing:
        print(f"\n{len(failing)} new problem{'s' if len(failing) != 1 else ''} at or above “{arguments.fail_on}”. "
              "The check fails.", file=out)


def sarif(results):
    """SARIF 2.1.0, which GitHub code scanning shows on the lines of a pull request."""
    used = sorted({item["finding"]["kind"] for item in results})
    rules = [{"id": kind, "name": RULES[kind]["name"].replace(" ", "").replace(",", ""),
              "shortDescription": {"text": f"WCAG {RULES[kind]['criterion']} {RULES[kind]['name']} (Level {RULES[kind]['level']})"},
              "helpUri": RULES[kind]["url"],
              "properties": {"tags": ["accessibility", "wcag", f"wcag{RULES[kind]['criterion']}"]}} for kind in used]
    level = {3: "error", 2: "warning"}
    entries = []
    for item in results:
        finding = item["finding"]
        message = f"{finding['title']}. {finding['detail']}"
        if (finding.get("suggestion") or {}).get("summary"):
            message += f" Suggested fix: {finding['suggestion']['summary']}"
        location = {"physicalLocation": {"artifactLocation": {"uri": item["file"] or item["page"]}}}
        if item["line"]:
            location["physicalLocation"]["region"] = {"startLine": item["line"]}
        entries.append({"ruleId": finding["kind"], "ruleIndex": used.index(finding["kind"]),
                        "level": level.get(int(priority.SEVERITY.get(finding["kind"], 1)), "note"),
                        "message": {"text": message}, "locations": [location],
                        "partialFingerprints": {"landmark/v1": item["fingerprint"]}})
    return {"$schema": "https://json.schemastore.org/sarif-2.1.0.json", "version": "2.1.0",
            "runs": [{"tool": {"driver": {"name": "Landmark", "version": __version__, "informationUri": REPOSITORY,
                                          "rules": rules}}, "results": entries}]}


def _what_to_do(item, edits):
    if item.get("fixed") and edits:
        return "In the suggested fix below"
    finding = item["finding"]
    words = " ".join(part for part in (finding.get("person"), (finding.get("suggestion") or {}).get("summary")) if part)
    return ("Needs a person. " + words).strip().replace("|", "\\|")


def markdown(pages, results, new, failing, arguments, edits=()):
    lines = ["## Landmark accessibility check", ""]
    if not results:
        lines.append("No problems found on the pages checked.")
        return "\n".join(lines) + "\n"
    lines.append(f"Checked {len(pages)} page{'s' if len(pages) != 1 else ''}: {len(results)} problems"
                 + (f", **{len(new)} new** in this change." if arguments.baseline else "."))
    lines += ["", "| | Problem | Where | Rule | What to do |", "| --- | --- | --- | --- | --- |"]
    for item in (new or results)[:30]:
        finding = item["finding"]
        rule = finding["rule"]
        place = f"`{item['file']}`" + (f" line {item['line']}" if item["line"] else "") if item["file"] else item["page"]
        mark = {3: "🔴", 2: "🟠"}.get(int(priority.SEVERITY.get(finding["kind"], 1)), "⚪")
        lines.append(f"| {mark} | {finding['title']} | {place} | [WCAG {rule['criterion']}]({rule['url']}) | {_what_to_do(item, edits)} |")
    if len(new or results) > 30:
        lines.append(f"\n…and {len(new or results) - 30} more in the full report.")
    shown = new or results
    ready = sum(bool(item.get("fixed") and edits) for item in shown)
    person = len(shown) - ready
    if ready:
        lines += ["", f"{ready} {'is' if ready == 1 else 'are'} in a suggested fix you can commit with one click."]
    if person:
        lines += ["", f"{person} need{'s' if person == 1 else ''} a person. Landmark doesn't guess what a control does, "
                  "or pick colors and focus styles for you, so these come with advice instead of a fix."]
    lines += ["", "Every suggested fix is checked in a fresh browser before it is offered. "
              "Nothing is changed without a person's approval."]
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(prog="landmark", description="Accessibility checks before every release.")
    commands = parser.add_subparsers(dest="command")
    run = commands.add_parser("check", help="check pages, folders or addresses")
    run.add_argument("targets", nargs="+", help="HTML files, folders of them, or web addresses")
    run.add_argument("--local", action="store_true", help="allow addresses on this computer (your own preview server)")
    run.add_argument("--crawl", type=int, default=0, help="also check up to N same-site pages linked from each address")
    run.add_argument("--baseline", help="a JSON file of problems already known; only new ones fail")
    run.add_argument("--update-baseline", action="store_true", help="save every problem found as known")
    run.add_argument("--fail-on", choices=list(LEVELS), default="blocking",
                     help="fail when a new problem is at least this bad (default: blocking)")
    run.add_argument("--json", help="write every result as JSON")
    run.add_argument("--sarif", help="write SARIF for GitHub code scanning")
    run.add_argument("--markdown", help="write a pull request comment")
    run.add_argument("--suggestions", help="write exact line edits for the fixes Landmark can prove")
    run.add_argument("--github-review", action="store_true",
                     help="post the results on the pull request, with one-click suggestions (needs GITHUB_TOKEN)")
    commands.add_parser("serve", help="open the Landmark workbench in your browser")
    commands.add_parser("mcp", help="run the MCP server for coding agents")
    arguments = parser.parse_args(argv)
    if arguments.command == "check":
        sys.exit(check(arguments))
    if arguments.command == "mcp":
        from .mcp_server import main as mcp
        sys.argv = sys.argv[:1]
        mcp()
        return
    from .server import main as serve
    sys.argv = sys.argv[:1]
    serve()


if __name__ == "__main__":
    main()
