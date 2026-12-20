"""Review an isolated repair proposal, then verify the approved revision."""

from datetime import datetime, timezone
from difflib import unified_diff
from hashlib import sha256
from hmac import compare_digest
import json
from math import isclose
from pathlib import Path
import re
from time import monotonic
from urllib.parse import urlsplit
from uuid import uuid4

from . import axe, behaviour, compliance, memory, priority, pullrequest, sandbox, scan, speech, suggest, truth, upstream
from .browser import BrowserUnavailable, inspect
from .library import ActiveContent
from .repairs import propose_repairs

LOCAL_HOSTS = ("localhost", "127.0.0.1")


_ID = re.compile(r"[a-z][a-z0-9-]{0,63}\Z")
_DIGEST = re.compile(r"[a-f0-9]{64}\Z")
_RUN_ID = re.compile(r"[a-f0-9]{32}\Z")
_PLAYBOOKS = {"heading", "current", "disabled", "name"}
MAX_REPORT_BYTES = 4000
MAX_SOURCE_BYTES = 128_000
MAX_PAGE_SOURCE_BYTES = 5 * 1024 * 1024  # whole pages checked without a bug report


class WorkflowError(ValueError):
    def __init__(self, status, message, *, own_browser=False):
        super().__init__(message)
        self.status = status
        self.own_browser = own_browser  # the site turns robots away; offer to check it from the person's browser


def load_cases(directory):
    directory = Path(directory)
    catalogue = json.loads((directory / "catalog.json").read_text(encoding="utf-8"))
    cases = {}
    for entry in catalogue:
        case_id = entry["id"]
        if not _ID.fullmatch(case_id) or case_id in cases:
            raise ValueError("Invalid case catalog ID")
        source = (directory / f"{case_id}.html").read_bytes().decode("utf-8")
        if not _bounded_text(source, MAX_SOURCE_BYTES):
            raise ValueError("Invalid case catalog source")
        cases[case_id] = {**entry, "html": source}
    return cases


class Workflow:
    def __init__(self, store, cases, *, library=None, rank_report=None,
                 get_engine_info=None, inspect_source=inspect, find_precedents=None,
                 upstream_fixes=None, second_opinion=axe.check, fetch_page=sandbox.fetch,
                 examine_page=None, judge_truth=truth.check, choose_title=truth.main_title):
        self.store = store
        self.cases = cases
        self.library = library
        if rank_report is None or get_engine_info is None:
            from .ranking import engine_info, rank
            rank_report = rank_report or rank
            get_engine_info = get_engine_info or engine_info
        self.rank_report = rank_report
        self.get_engine_info = get_engine_info
        self.inspect_source = inspect_source
        self.second_opinion = second_opinion
        self.fetch_page = fetch_page
        # The behaviour tests need the real browser; a stubbed inspection means a test that doesn't want them.
        self.examine_page = examine_page if examine_page is not None else (
            behaviour.check_static if inspect_source is inspect else None)
        self.judge_truth = judge_truth
        self.choose_title = choose_title
        self._voices = {}
        self.memory = memory.Memory(Path(library.path).parent) if library is not None else None
        if find_precedents is None:
            from .history import find as find_precedents
        self.find_precedents = find_precedents
        self.upstream_fixes = upstream.load() if upstream_fixes is None else upstream_fixes

    def workspace(self):
        return {
            "cases": [*self.cases.values(), *(for_display(case) for case in self._local_cases())],
            "runs": self.store.list_runs(),
            "engine": self.get_engine_info(),
        }

    def _local_cases(self):
        return self.library.list() if self.library is not None else []

    def analyze(self, case_id, report=None, *, source=None):
        if not isinstance(case_id, str) or not _ID.fullmatch(case_id):
            raise WorkflowError(404, "Case not found.")
        case = self.cases.get(case_id)
        if case is None:
            case = next((entry for entry in self._local_cases() if entry["id"] == case_id), None)
        if case is None:
            raise WorkflowError(404, "Case not found.")
        report = case["report"] if report is None else report
        source = case["html"] if source is None else source
        if not _bounded_text(report, MAX_REPORT_BYTES):
            raise WorkflowError(400, f"Enter a report of 1 to {MAX_REPORT_BYTES} UTF-8 bytes.")
        if not _bounded_text(source, MAX_SOURCE_BYTES):
            raise WorkflowError(400, f"Provide HTML of 1 to {MAX_SOURCE_BYTES} UTF-8 bytes.")

        started = monotonic()
        run = {
            "id": uuid4().hex, "caseId": case_id, "report": report, "createdAt": _timestamp(),
            "status": "blocked", "engine": "unavailable", "model": None, "rankings": [],
            "decision": "", "diff": None, "digest": None, "before": [], "after": [],
            "events": [], "elapsedMs": 0, "precedents": None,
            "source": {"path": case["sourcePath"], "revision": case.get("sourceRevision"),
                       "prUrl": case.get("url"), "inputSha256": _source_digest(source)},
            "verifiedSourceSha256": None,
            "witness": {"before": {}, "after": None},
            "gate": None, "screenReader": {"before": None, "after": None}, "upstream": None,
        }
        _event(run, "Source", f"Read {len(source.encode('utf-8')):,} bytes of local HTML.")
        changes = propose_repairs(source)
        try:
            baseline = self.inspect_source(source)
        except BrowserUnavailable as exc:
            baseline = None
            run["status"] = "failed"
            run["decision"] = str(exc)
            _event(run, "Chromium", str(exc))
        if baseline is not None:
            reproduced = _reproduced_defects(baseline)
            run["before"] = _before_checks(baseline, reproduced)
            run["witness"]["before"] = _witness(baseline, reproduced)
            run["screenReader"]["before"] = baseline.get("outline")
            count = len(reproduced)
            _event(run, "Chromium", f"Reproduced {count} accessibility issue{'s' if count != 1 else ''} in the local HTML.")

        result = self.rank_report(report)
        run.update(engine=result["mode"], model=result["model"], rankings=result["rankings"])
        _event(run, "Rank", _ranking_detail(run))
        run["precedents"] = self.find_precedents(report)
        _event(run, "History", _precedent_detail(run["precedents"]))
        proposal = None
        if baseline is not None:
            proposal = _decide(run, case, source, changes, baseline, reproduced)
        run["gate"] = _gate(run, changes, reproduced if baseline is not None else None)
        run["elapsedMs"] = _milliseconds(started)
        self.store.insert(run, proposal)
        return run

    def check_url(self, address, *, local=False):
        """Fetch one public page in the sandbox and report on it. Sites are never edited.

        local=True also allows the person's own preview server on this computer (localhost or
        127.0.0.1, with its port). Every other private address is still refused."""
        if not isinstance(address, str):
            raise WorkflowError(400, "Enter a web address, such as https://example.com.")
        try:
            if local:
                parts = urlsplit(address)
                if parts.scheme not in ("http", "https") or parts.hostname not in LOCAL_HOSTS or not parts.port:
                    raise WorkflowError(400, "A preview server address looks like http://localhost:5173.")
                fetched = self.fetch_page(address, test_hosts=(f"{parts.hostname}:{parts.port}",))
            else:
                fetched = self.fetch_page(address)
        except sandbox.FetchError as exc:
            raise WorkflowError(422, str(exc), own_browser=getattr(exc, "own_browser", False)) from exc
        try:
            case = self.library.add_site(fetched["html"], url=fetched["url"], title=fetched["title"])
        except (ValueError, AssertionError) as exc:
            raise WorkflowError(422, str(exc) or "The page could not be read.") from exc
        return case, self._scan(case, {}, observed=fetched.get("observed"))

    def check_capture(self, payload):
        """Report on a page a person opened in their own browser and sent here (Landmark Lens, or the
        Check with Landmark bookmark). They passed any robot check themselves; Landmark only reads
        what they were shown, and never edits the site."""
        from . import stylesheets
        from .service import _captured
        from .snapshot import snapshot, stylesheet_links

        if (not isinstance(payload, dict) or not all(isinstance(payload.get(name), str) for name in ("url", "html"))
                or not re.match(r"https?://", payload["url"])):
            raise WorkflowError(400, "Send the page's address and HTML.")
        # An older bookmark left its own "Landmark is reading this page" note in the copy, and the person's
        # password manager or spell checker marks up their copy of the page. Neither is part of the site.
        html = re.sub(r'<div id="landmark-capture-note"[^>]*>[^<]*</div>', "", payload["html"])
        payload = {**payload, "html": _EXTENSION_TAGS.sub("", _EXTENSION_MARKS.sub("", html))}
        styles = payload.get("styles") if isinstance(payload.get("styles"), dict) else {}
        styles = {str(address)[:2000]: text for address, text in list(styles.items())[:200] if isinstance(text, str)}
        try:
            unread = [address for address in stylesheet_links(payload["html"], payload["url"]) if address not in styles]
            fetched = stylesheets.fetch(unread) if unread else {}
            html = snapshot(payload["html"], payload["url"], None, lambda address: styles.get(address, fetched.get(address)),
                            keep_missing=True)
            case = self.library.add_site(html, url=payload["url"], title=str(payload.get("title") or "")[:120])
        except (ValueError, AssertionError) as exc:
            raise WorkflowError(422, str(exc) or "The page could not be read.") from exc
        run = self._scan(case, {}, observed=_captured(payload.get("observed")) or {"partial": True},
                         styles={"sent": len(styles), "fetched": len(fetched), "missing": len(unread) - len(fetched)})
        return case, run

    def check_page(self, payload):
        """Check HTML a person supplied. A page that contains code is reported on as a cleaned copy."""
        try:
            try:
                case = self.library.add_page(payload)
            except ActiveContent:
                case = self.library.add_copy(payload)
        except (ValueError, AssertionError) as exc:
            raise WorkflowError(400, str(exc)) from exc
        return case, self.scan_page(case["id"])

    def scan_page(self, case_id):
        """Check a whole page without a bug report and propose every safe fix at once."""
        return self._scan(self._case(case_id), {})

    def apply_suggestions(self, run_id, choices, skip=None):
        """Turn the suggestions a person accepted, plus the safe fixes they kept, into a new proposal to approve.

        ``skip`` lists the safe fixes the person unticked. Those parts of the page stay as they are."""
        previous = self._entry(run_id)[0]
        if previous.get("mode") != "scan" or previous["status"] not in ("proposed", "blocked") or previous.get("reportOnly"):
            raise WorkflowError(409, "Suggestions can only be applied to a page check that is still open.")
        skip = [] if skip is None else skip
        if (not isinstance(choices, dict) or len(choices) > 1000
                or not all(isinstance(key, str) and isinstance(value, str) for key, value in choices.items())
                or not isinstance(skip, list) or len(skip) > 1000 or not all(isinstance(key, str) for key in skip)):
            raise WorkflowError(400, "Send the suggestions you chose and the fixes you left out.")
        certain = {finding["key"] for finding in previous.get("findings") or [] if "fix" in finding or finding.get("skipped")}
        if not set(skip) <= certain:
            raise WorkflowError(400, "Only a certain fix can be left out.")
        if not choices and set(skip) == set(previous.get("skipped") or []):
            raise WorkflowError(400, "Choose a suggestion, or untick a fix, first.")
        offered = {finding["key"]: finding.get("suggestion") for finding in previous.get("findings") or []}
        cleaned = {}
        for key, value in choices.items():
            cleaned[key] = suggest.clean_choice(offered.get(key), value)
            if cleaned[key] is None:
                raise WorkflowError(400, "One of the suggestions has a value that can’t be used. Check it and try again.")
        return self._scan(self._case(previous["caseId"]), cleaned, previous, skipped=frozenset(skip))

    def _scan(self, case, accepted, previous=None, observed=None, styles=None, skipped=frozenset()):
        source = case["html"]
        if not _bounded_text(source, MAX_PAGE_SOURCE_BYTES):
            raise WorkflowError(400, "Provide a page of at most 5 MB.")
        started = monotonic()
        run = _new_run(case, case["report"], source)
        run["mode"] = "scan"
        run["reportOnly"] = bool(case.get("reportOnly"))
        _event(run, "Source", f"Read {len(source.encode('utf-8')):,} bytes of " + (
            f"HTML copied from {case['savedFrom']}." if case.get("kind") == "site" and case.get("savedFrom") else "local HTML."))
        proposal = None
        try:
            baseline = self.inspect_source(source)
        except BrowserUnavailable as exc:
            run["status"] = "failed"
            run["decision"] = str(exc)
            _event(run, "Chromium", str(exc))
        else:
            reproduced = _reproduced_defects(baseline)
            if styles and styles["fetched"]:
                _event(run, "Source", f"The page’s own rules kept {styles['fetched'] + styles['missing']} stylesheet"
                                      f"{'s' if styles['fetched'] + styles['missing'] != 1 else ''} from the bookmark, so Landmark "
                                      f"read {styles['fetched']} from {'their' if styles['fetched'] != 1 else 'its'} public address once, without cookies.")
            if scan.SEPARATE_STYLES.search(source):
                run["stylesMissing"] = styles["missing"] if styles else True
                _event(run, "Chromium", (f"{styles['missing']} of the page’s stylesheets couldn’t be read, so colors were not checked."
                                         if styles else "The page keeps its styles in separate files that weren’t supplied, so colors were not checked."))
            findings, patched, details = scan.plan(source, baseline, reproduced, accepted, skipped=skipped)
            if skipped:
                run["skipped"] = sorted(skipped)
                run["basedOn"] = previous["id"]
                _event(run, "Choices", f"A person left out {len(skipped)} of the certain fix{'es' if len(skipped) != 1 else ''}. "
                                       "Those parts of the page stay as they are.")
            if accepted:
                findings, patched, details, refused = self._rehearse(source, baseline, reproduced, accepted, skipped)
                run["basedOn"] = previous["id"]
                count = len((details or {}).get("applied", []))
                _event(run, "Suggestions", f"A person accepted {len(accepted)} suggestion{'s' if len(accepted) != 1 else ''}. "
                                           f"A trial run in Chromium kept {count}." if refused else
                       f"A person accepted {count} suggestion{'s' if count != 1 else ''}, and a trial run in Chromium confirmed them.")
            observed = self._observe(run, source, observed)
            extra = behaviour.findings(observed)
            found, run["truth"] = self.judge_truth(observed) if observed and self.judge_truth else ([], None)
            if run["truth"]:
                _event(run, "SIE", _truth_detail(run["truth"]))
            run["behaviour"] = behaviour.summary(observed)
            run["widgets"] = (observed or {}).get("widgets") or []
            if extra:
                _event(run, "Chromium", f"Used the page with the keyboard, zoom, wider spacing and reduced motion: "
                                        f"{len(extra)} problem{'s' if len(extra) != 1 else ''} only show up that way.")
            findings = findings + extra + found
            named = (run["truth"] or {}).pop("named", None) or {}
            for finding in findings:  # icon buttons SIE named from their picture, where nothing else could
                if finding["key"] in named and (finding.get("suggestion") or {}).get("needsInput"):
                    finding["suggestion"] = named[finding["key"]]
            if run["truth"] is not None:
                run["truth"]["named"] = len(named)
            self._choose_title(run, findings)
            if self.memory is not None:
                if accepted:
                    learned = self.memory.remember(previous.get("findings") or [], accepted,
                                                   case.get("savedFrom") or case.get("sourcePath") or case["id"])
                    if learned:
                        _event(run, "Memory", f"Remembered {learned} name{'s' if learned != 1 else ''} the person chose, "
                                              "to suggest the same name for the same element next time.")
                recalled, how = self.memory.recall([finding for finding in findings if finding["key"] not in accepted])
                if recalled:
                    _event(run, "Memory", f"Suggested {recalled} name{'s' if recalled != 1 else ''} the team chose before "
                                          f"({how['same']} for the same element, {how['similar']} for a very similar one).")
            run["findings"] = findings
            run["priority"] = priority.rank(findings)
            if run["priority"]:
                summary = run["priority"]["summary"]
                _event(run, "Priority", f"Placed each problem on a user journey "
                                        f"({'with SIE' if run['priority']['method']['method'] == 'sie' else 'by keywords, without SIE'}) "
                                        f"and found {summary['causes']} shared cause{'s' if summary['causes'] != 1 else ''} "
                                        f"behind {summary['grouped']} problems.")
            run["unsure"] = {"contrast": (baseline.get("audit") or {}).get("contrastUnsure", 0)}
            run["before"] = scan.before_checks(findings)
            run["screenReader"]["before"] = baseline.get("outline")
            fixable = sum("fix" in finding for finding in findings)
            _event(run, "Chromium", f"Checked the whole page and found {len(findings)} problem"
                                    f"{'s' if len(findings) != 1 else ''}, {fixable} with a safe fix.")
            run["axe"] = {"before": self._axe(run, source), "after": None}
            if run["reportOnly"]:
                run["status"] = "reported" if findings else "clean"
                run["decision"] = ("This is a report only. Landmark found these problems and changed nothing." if findings
                                   else "Landmark found none of the problems it checks for.")
                _event(run, "Guardrail", "Report only. Landmark edits only plain HTML that someone gave it to fix.")
            elif patched is not None:
                proposal = {"playbook": "scan", "original": source, "patched": patched,
                            "baseline": baseline, "scan": details, "axe": run["axe"]["before"]}
                run["status"] = "proposed"
                run["decision"] = "Landmark wrote safe fixes for the problems it can fix. Review them before anything is applied."
                run["diff"] = _unified_diff(source, patched, case["sourcePath"])
                run["digest"] = _proposal_digest(run, proposal)
                _event(run, "Diff", f"Prepared {fixable} fix{'es' if fixable != 1 else ''} and the approval digest.")
            elif findings:
                run["decision"] = "Every problem found needs a person's judgment. Nothing was changed."
                _event(run, "Guardrail", run["decision"])
            else:
                run["status"] = "clean"
                run["decision"] = "Landmark found none of the problems it checks for."
        run["elapsedMs"] = _milliseconds(started)
        self.store.insert(run, proposal)
        return run

    def _choose_title(self, run, findings):
        """With SIE, recommend the heading that says what the page is about, not just the largest one."""
        finding = next((item for item in findings if item["kind"] == "heading" and (item.get("suggestion") or {}).get("choose")), None)
        if finding is None:
            return
        choose = finding["suggestion"].pop("choose")
        picked = self.choose_title(choose) if self.choose_title else None
        if picked:
            heading, _ = picked
            finding["suggestion"].update(
                summary=f"Consider making “{heading[:80]}” the main heading (h1).",
                basis=f"SIE’s Qwen3 reranker compared {len(choose['candidates'])} headings with the page’s title, "
                      f"“{choose['title'][:60]}”, and this one says it best")
            _event(run, "SIE", f"Compared {len(choose['candidates'])} headings with the page’s title, with 1 Score call, "
                               "to recommend the main heading.")

    def _observe(self, run, source, supplied):
        """What using the page showed. A capture from Landmark Lens brings only pictures and script
        addresses from the person's browser; everything else is tested here, on the copy."""
        if supplied is not None and not supplied.get("partial"):
            return supplied
        observed = self._examine(run, source)
        if supplied and observed is not None:
            pictures = (supplied.get("truth") or {}).get("images") or []
            if pictures:
                observed.setdefault("truth", {})["images"] = pictures
            observed["widgets"] = behaviour.widgets(supplied.get("scripts") or [])
        return observed

    def _examine(self, run, source):
        if self.examine_page is None:
            return None
        try:
            return self.examine_page(source)
        except BrowserUnavailable as exc:
            _event(run, "Chromium", str(exc))
            return None

    def _rehearse(self, source, baseline, reproduced, accepted, skipped=frozenset()):
        """Try the accepted suggestions in Chromium first, so one that has no effect can't sink the rest."""
        accepted, important, refused = dict(accepted), set(), []
        for _ in range(3):
            findings, patched, details = scan.plan(source, baseline, reproduced, accepted, important, skipped)
            applied = (details or {}).get("applied", [])
            if not applied:
                break
            try:
                observed = self.inspect_source(patched)
            except BrowserUnavailable as exc:
                raise WorkflowError(503, str(exc)) from exc
            left = {item["key"] for item in scan.plan(patched, observed, _reproduced_defects(observed))[0]}
            stuck = [key for key in applied if key in left]
            if not stuck:
                break
            for key in stuck:
                if key.startswith("contrast:") and key not in important:
                    important.add(key)
                else:
                    refused.append(key)
                    del accepted[key]
        for finding in findings:
            if finding["key"] in refused:
                finding["person"] += " Landmark tried the value you chose, and the browser still reported the problem."
        return findings, patched, details, refused

    def _axe(self, run, source):
        if self.second_opinion is None:
            return None
        result = self.second_opinion(source)
        if result is None:
            _event(run, "axe", "The axe second opinion was not available.")
        else:
            total = sum(item["count"] for item in result["violations"])
            _event(run, "axe", f"axe-core {result['version']} found {total} problem{'s' if total != 1 else ''} "
                               f"on the same page, as a second opinion.")
        return result

    def _case(self, case_id):
        if not isinstance(case_id, str) or not _ID.fullmatch(case_id):
            raise WorkflowError(404, "Case not found.")
        case = self.cases.get(case_id) or next(
            (entry for entry in self._local_cases() if entry["id"] == case_id), None)
        if case is None:
            raise WorkflowError(404, "Case not found.")
        return case

    def get_run(self, run_id):
        return self._entry(run_id)[0]

    def view(self, run_id, *, after=False):
        """The page a run checked, or its fixed version, for the See it view."""
        run = self._entry(run_id)[0]
        if after:
            if run["status"] != "verified":
                raise WorkflowError(409, "Only a verified run has a fixed page to show.")
            return self.get_source(run_id)
        return self._case(run["caseId"])["html"]

    def get_source(self, run_id):
        self._entry(run_id)
        source = self.store.source(run_id)
        if source is None:
            raise WorkflowError(409, "This run has no verified source to download.")
        return source

    def pull_request(self, run_id):
        run = self._entry(run_id)[0]
        if run["status"] != "verified":
            raise WorkflowError(409, "Only a verified run has a pull request to download.")
        case = self.cases.get(run["caseId"]) or next(
            (entry for entry in self._local_cases() if entry["id"] == run["caseId"]), None)
        if case is None:
            raise WorkflowError(404, "Case not found.")
        return pullrequest.render(run, case)

    def report(self, run_id):
        """A page check that changed nothing still produces a report a person can act on."""
        run = self._entry(run_id)[0]
        if run.get("mode") != "scan" or run["status"] not in ("blocked", "clean", "reported", "proposed"):
            raise WorkflowError(409, "Only a page check that changed nothing has a report to download.")
        case = self.cases.get(run["caseId"]) or next(
            (entry for entry in self._local_cases() if entry["id"] == run["caseId"]), None)
        if case is None:
            raise WorkflowError(404, "Case not found.")
        return pullrequest.render_report(run, case)

    def conformance(self, run_id):
        """A draft conformance report (WCAG part of an ACR) for a page check."""
        run = self._entry(run_id)[0]
        if run.get("mode") != "scan":
            raise WorkflowError(409, "Only a page check has a conformance report.")
        case = self.cases.get(run["caseId"]) or next(
            (entry for entry in self._local_cases() if entry["id"] == run["caseId"]), {})
        return compliance.render(run, case.get("savedFrom") or case.get("sourcePath") or run["caseId"])

    def listen(self, run_id, part, *, speak=True):
        """What a screen reader says on the page, as text and, with SIE, as speech.

        With speak=False only the words come back (and any speech already made), so reading the
        words never spends an SIE call."""
        run = self._entry(run_id)[0]
        outline = (run.get("screenReader") or {}).get(part)
        if not outline:
            raise WorkflowError(409, "There is nothing to read out for this run.")
        text = speech.words(outline)
        if not speak:
            return text, self._voices.get(run_id, {}).get(part)
        voices = self._voices.setdefault(run_id, {})
        if voices.get(part) is None:
            try:
                audio = speech.speak(text)
            except Exception:  # speech is for people to listen to; its absence never changes a result
                audio = None
            if audio:  # a failed try isn't kept, so the next click tries again
                voices[part] = audio
        return text, voices.get(part)

    def _entry(self, run_id):
        if not isinstance(run_id, str) or not _RUN_ID.fullmatch(run_id):
            raise WorkflowError(404, "Run not found.")
        stored = self.store.get(run_id)
        if stored is None:
            raise WorkflowError(404, "Run not found.")
        return stored

    def approve(self, run_id, digest):
        started = monotonic()
        if not isinstance(digest, str) or not _DIGEST.fullmatch(digest):
            raise WorkflowError(400, "Provide the full review digest.")
        run, proposal = self._entry(run_id)
        if not proposal or not run["digest"]:
            raise WorkflowError(409, "This run has no proposal to approve.")
        expected = _proposal_digest(run, proposal)
        if not compare_digest(digest, run["digest"]) or not compare_digest(digest, expected):
            raise WorkflowError(409, "The digest does not match this run's proposal.")
        if run["status"] != "proposed":
            return run

        _event(run, "Approval", "Matched the digest to this run's proposed source revision.")
        approved_source = None
        try:
            observed = self.inspect_source(proposal["patched"])
            if proposal["playbook"] == "scan":
                remaining, _, _ = scan.plan(proposal["patched"], observed, _reproduced_defects(observed))
                run["after"] = scan.verify(proposal, proposal["baseline"], observed, remaining, _verify_playbook)
                run["findingsAfter"] = remaining
                if proposal.get("axe") is not None:
                    run["axe"]["after"] = self._axe(run, proposal["patched"])
                    run["after"].append(axe.compare(proposal["axe"], run["axe"]["after"]))
            else:
                run["after"] = _after_checks(proposal["playbook"], proposal["baseline"], observed)
                run["witness"]["after"] = _witness(observed, [proposal["playbook"]])
            run["screenReader"]["after"] = observed.get("outline")
            _event(run, "Chromium", "Rechecked the approved revision in a fresh, isolated browser.")
            if all(check["passed"] for check in run["after"]):
                run["status"] = "verified"
                run["decision"] = "The approved edit passed verification and was saved to this run's local workspace."
                approved_source = proposal["patched"]
                run["verifiedSourceSha256"] = _source_digest(approved_source)
                _event(run, "Workspace", "Saved the verified HTML revision to the run's private workspace.")
                run["upstream"] = upstream.audit(run["caseId"], run["diff"], self.upstream_fixes)
                if run["upstream"]:
                    found = run["upstream"]
                    _event(run, "Audit", f'Compared the verified edit with Bootstrap\'s merged fix #{found["pr"]}: '
                                         f'{found["matched"]} of {found["total"]} changed lines match.')
            else:
                run["status"] = "failed"
                run["decision"] = "Verification found a failed check. The local revision was discarded."
        except BrowserUnavailable as exc:
            run["status"] = "failed"
            run["decision"] = str(exc)
            run["after"] = [_check("Fresh Chromium verification", False, str(exc))]
            _event(run, "Chromium", str(exc))

        run["elapsedMs"] += _milliseconds(started)
        if self.store.publish(run, approved_source):
            return run
        return self.get_run(run_id)


def for_display(case):
    """The workbench shows source as text, so it never needs megabytes of a saved site."""
    html = case["html"]
    return {**case, "html": html[:200_000], "htmlClipped": len(html)} if len(html) > 200_000 else case


def _new_run(case, report, source):
    return {
        "id": uuid4().hex, "caseId": case["id"], "report": report, "createdAt": _timestamp(),
        "status": "blocked", "engine": "unavailable", "model": None, "rankings": [],
        "decision": "", "diff": None, "digest": None, "before": [], "after": [],
        "events": [], "elapsedMs": 0, "precedents": None,
        "source": {"path": case["sourcePath"], "revision": case.get("sourceRevision"),
                   "prUrl": case.get("url"), "inputSha256": _source_digest(source)},
        "verifiedSourceSha256": None,
        "witness": {"before": {}, "after": None},
        "gate": None, "screenReader": {"before": None, "after": None}, "upstream": None,
    }


def _verify_playbook(playbook, before, after):
    verify = {"heading": _verify_heading, "current": _verify_current, "disabled": _verify_disabled}[playbook]
    return verify(before[playbook], after[playbook])


def _bounded_text(value, limit):
    if not isinstance(value, str) or not value.strip() or "\x00" in value:
        return False
    try:
        return len(value.encode("utf-8")) <= limit
    except UnicodeEncodeError:
        return False


def _timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _milliseconds(started):
    return round((monotonic() - started) * 1000)


def _joined(parts):
    """“a”, “a and b”, “a, b and c”."""
    return " and ".join(parts) if len(parts) < 3 else ", ".join(parts[:-1]) + " and " + parts[-1]


def _event(run, tool, detail):
    run["events"].append({"tool": tool, "detail": detail, "at": _timestamp()})


def _ranking_detail(run):
    modes = {"live": "Live SIE", "serverless": "Live SIE Serverless", "recorded": "Recorded SIE",
             "unavailable": "SIE unavailable"}
    mode = modes[run["engine"]]
    if not run["rankings"]:
        return f"{mode}. No playbook ranking for this report."
    return f'{mode} ranked {run["rankings"][0]["title"]} first.'


def _truth_detail(summary):
    if summary["status"] == "abstained":
        return f"Names weren’t checked for truth: {summary['reason']}"
    checked = summary["checked"]
    parts = [f"{checked[name]} {label}" for name, label in (("images", "pictures"), ("links", "links"),
                                                            ("fields", "labels"), ("sections", "headings")) if checked.get(name)]
    calls = summary["calls"]
    named = summary.get("named") or 0
    named = len(named) if isinstance(named, dict) else named
    if not parts and not checked.get("icons"):
        return "Found no picture descriptions to check, so SIE wasn’t called."
    return (f"Checked whether names are true for {_joined(parts) or 'no named elements'}, with "
            f"{calls['encode']} Encode, {calls['score']} Score and {calls['generate']} Generate calls. "
            f"{summary['found']} name{'s' if summary['found'] != 1 else ''} looked wrong."
            + (f" Looked at {checked['icons']} icon button{'s' if checked['icons'] != 1 else ''} with no name and suggested "
               f"{named} name{'s' if named != 1 else ''} where the vision model and SigLIP agreed."
               if checked.get("icons") else ""))


def _precedent_detail(found):
    if not found or not found.get("results"):
        return "No SIE precedent search is available for this report."
    top = found["results"][0]
    return (f'SIE searched {found["corpusSize"]} merged Bootstrap accessibility PRs. '
            f'Closest precedent: #{top["pr"]} {top["title"]}.')


# Attributes and elements that browser extensions add to the page someone has open.
_EXTENSION_MARKS = re.compile(
    r'\s(?:data-(?:dashlane|lastpass|com-onepassword|bitwarden|np)-[\w-]+|data-gramm[\w-]*|data-gr-ext-installed'
    r'|data-new-gr-c-s-check-loaded|data-ms-editor|data-kwimpalastatus)(?:="[^"]*"|=\'[^\']*\')?')
_EXTENSION_TAGS = re.compile(r'<(grammarly-[\w-]+)\b[^>]*>.*?</\1>', re.S)


def _proposal_digest(run, proposal):
    content = ["landmark-v1", run["id"], run["caseId"], proposal]
    return sha256(json.dumps(content, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def _source_digest(source):
    return sha256(source.encode("utf-8")).hexdigest()


def _decide(run, case, source, changes, baseline, reproduced):
    rankings = run["rankings"]
    if "name" in reproduced:
        reason = "Unnamed buttons need human review. The intended actions cannot be determined from the rendered controls."
    elif run["engine"] == "unavailable" or not rankings:
        reason = "No SIE ranking is available for this report. The local source is held for review."
    elif len(rankings) > 1 and isclose(rankings[0]["score"], rankings[1]["score"], abs_tol=1e-6):
        reason = "The top SIE candidates are tied. The local source is held for review."
    elif rankings[0]["id"] not in _PLAYBOOKS or reproduced != [rankings[0]["id"]]:
        reason = "The top SIE candidate did not match a single reproduced issue. The local source is held for review."
    elif set(changes) != {rankings[0]["id"]}:
        reason = "The source did not meet the selected playbook's safe editing conditions."
    else:
        playbook = rankings[0]["id"]
        patched = changes[playbook]
        proposal = {"playbook": playbook, "original": source, "patched": patched, "baseline": baseline}
        run["status"] = "proposed"
        run["decision"] = "The top SIE playbook matched the reproduced issue and source checks. Review the proposed edit."
        label = case["sourcePath"]
        run["diff"] = _unified_diff(source, patched, label)
        run["digest"] = _proposal_digest(run, proposal)
        _event(run, "Guardrail", "Chromium and the source edit matched the top-ranked playbook.")
        _event(run, "Diff", "Prepared the per-run edit and its approval digest.")
        return proposal

    run["decision"] = reason
    _event(run, "Guardrail", reason)
    return None


_PLAYBOOK_NAMES = {"heading": "Level-one heading", "current": "Current-page state",
                   "disabled": "Disabled state", "name": "Button names"}


def _gate(run, changes, reproduced):
    """Summarize the three independent signals that must agree before a proposal."""
    top = run["rankings"][0] if run["rankings"] else None

    def signal(found, detail):
        return {"found": found, "labels": [_PLAYBOOK_NAMES.get(item, item) for item in found],
                "detail": detail}

    sie = [top["id"]] if top else []
    return {
        "sie": signal(sie, f'Top-ranked playbook, score {top["score"]:.4f}' if top else "No ranking available"),
        "chromium": signal(reproduced or [], "Browser not available" if reproduced is None
                           else "Defects reproduced in the rendered page" if reproduced
                           else "No supported defect reproduced"),
        "source": signal(sorted(changes), "Safe, bounded edits the markup allows" if changes
                         else "No safe edit matches this markup"),
        "agreed": run["status"] == "proposed",
    }


def _unified_diff(source, patched, label):
    lines = unified_diff(_source_lines(source), _source_lines(patched),
                         fromfile=f"a/{label}", tofile=f"b/{label}")
    return "".join(line if line.endswith("\n") else f"{line}\n\\ No newline at end of file\n"
                   for line in lines)


def _source_lines(source):
    lines = source.split("\n")
    return [*(f"{line}\n" for line in lines[:-1]), *([lines[-1]] if lines[-1] else [])]


def _check(label, passed, detail):
    return {"label": label, "passed": passed, "detail": detail}


def _reproduced_defects(state):
    found = []
    heading = state["heading"]
    title = heading["title"]
    if (title and title["tag"] == "h2" and heading["namedTitle"] and heading["forms"]
            and heading["levelOne"] == 0 and heading["mainLevelTwo"] == 1):
        found.append("heading")
    current = state["current"]
    if (current["isLink"] and current["count"] == 1 and current["ownerCurrent"] == "page"
            and not current["linkCurrent"] and current["link"]["tabIndex"] >= 0
            and any(link["visible"] for link in current["siblings"])):
        found.append("current")
    disabled = state["disabled"]
    if (disabled["isTab"] and not disabled["isDisabled"] and disabled["enabledTabs"] > 1
            and disabled["tab"]["disabled"] is None):
        found.append("disabled")
    if state["name"]["unnamed"]:
        found.append("name")
    return found


def _before_checks(state, reproduced):
    checks = []
    if "heading" in reproduced:
        heading = state["heading"]
        title = heading["title"]["text"]
        checks.extend([
            _check("Level-one heading", False, f'Chromium exposes “{title}” as level 2 and finds no level-one heading.'),
            _check("Form baseline", True, f'Captured {len(heading["controls"])} form controls and the title typography.'),
        ])
    if "current" in reproduced:
        current = state["current"]
        label = current["link"]["text"]
        checks.extend([
            _check("Current page on its link", False, f'The list item owns aria-current="page". The “{label}” link has no current state.'),
            _check("Pagination baseline", True, f'Captured the destination and focus state of {len(current["siblings"])} neighboring links.'),
        ])
    if "disabled" in reproduced:
        disabled = state["disabled"]
        label = disabled["tab"]["text"]
        neighbors = disabled["enabledTabs"] - 1
        checks.extend([
            _check("Disabled tab state", False, f'Chromium exposes the visually disabled “{label}” tab as enabled.'),
            _check("Tab baseline", True, f'Captured its destination and tabindex plus {neighbors} enabled neighboring tabs.'),
        ])
    if "name" in reproduced:
        total = state["name"]["buttons"]
        unnamed = state["name"]["unnamed"]
        checks.append(_check("Button accessible names", False,
                             f"Chromium found {unnamed} of {total} exposed buttons with an empty accessible name."))
    if not checks:
        checks.append(_check("Supported defect scan", True, "Chromium found no matching accessibility defect."))
    return checks


def _witness(state, playbooks):
    result = {}
    for playbook in playbooks:
        observed = state[playbook]
        if playbook == "heading":
            result[playbook] = {"target": observed["title"], "exposedLevelOne": observed["levelOne"],
                                "formControls": len(observed["controls"])}
        elif playbook == "current":
            result[playbook] = {"link": observed["link"], "ownerCurrent": observed["ownerCurrent"],
                                "linkCurrent": observed["linkCurrent"], "currentMarkers": observed["count"],
                                "neighborLinks": len(observed["siblings"])}
        elif playbook == "disabled":
            result[playbook] = {"tab": observed["tab"], "exposedDisabled": observed["isDisabled"],
                                "enabledTabs": observed["enabledTabs"]}
        else:
            result[playbook] = {"role": "button", **observed}
        snapshot = observed.get("accessibilitySnapshot")
        if snapshot:
            result[playbook]["accessibilitySnapshot"] = snapshot
    return result


def _after_checks(playbook, baseline, current):
    if playbook == "heading":
        checks = _verify_heading(baseline[playbook], current[playbook])
    elif playbook == "current":
        checks = _verify_current(baseline[playbook], current[playbook])
    else:
        checks = _verify_disabled(baseline[playbook], current[playbook])
    checks.append(_check("Button accessible names", baseline["name"] == current["name"],
                         f'Chromium exposes {current["name"]["buttons"]} buttons, {current["name"]["unnamed"]} unnamed.'))
    return checks


def _verify_heading(before, after):
    expected = before["title"]
    title = after["title"]
    level_one = bool(title and title["tag"] == "h1" and after["levelOne"] == after["mainLevelOne"] == 1
                     and after["namedTitle"] and title["text"] == expected["text"] and title["id"] == expected["id"])
    typography = bool(title and title["typography"] == expected["typography"])
    unchanged = all(before[field] == after[field] for field in ("forms", "controls", "otherHeadings"))
    return [
        _check("Level-one heading", level_one,
               f'Chromium found {after["levelOne"]} exposed level-one heading(s) and {after["mainLevelOne"]} in main.'),
        _check("Title typography", typography, "Compared the title's computed typography before and after."),
        _check("Form and neighboring headings", unchanged,
               f'Compared {len(after["controls"])} form controls and {len(after["otherHeadings"])} other headings.'),
    ]


def _verify_current(before, after):
    active = (after["count"] == 1 and after["isLink"] and after["ownerCurrent"] is None
              and after["linkCurrent"] == "page")
    unchanged = after["siblings"] == before["siblings"] and after["link"] == before["link"]
    return [
        _check("Current page on its link", active,
               f'Chromium found {after["count"]} current-page marker(s). The link state is {after["linkCurrent"] or "absent"}.'),
        _check("Pagination destinations and focus", unchanged,
               f'Compared the active link and {len(after["siblings"])} neighboring links.'),
    ]


def _verify_disabled(before, after):
    expected = {**before["tab"], "disabled": "true"}
    disabled = bool(after["tab"] and after["isTab"] and after["isDisabled"] and after["tab"]["disabled"] == "true")
    unchanged = after["tab"] == expected and after["neighbors"] == before["neighbors"]
    enabled = after["enabledTabs"] == before["enabledTabs"] - 1
    state = "disabled" if after["isDisabled"] else "enabled or absent"
    attribute = after["tab"]["disabled"] if after["tab"] else None
    return [
        _check("Disabled tab state", disabled,
               f'Chromium reports the target tab as {state}. Its aria-disabled value is {attribute or "absent"}.'),
        _check("Tab destinations and focus", unchanged,
               "Compared the disabled anchor's href, tabindex, and pointer-event style with the original."),
        _check("Neighboring tabs remain enabled", enabled and unchanged,
               f'Chromium exposes {after["enabledTabs"]} enabled neighboring tabs.'),
    ]
