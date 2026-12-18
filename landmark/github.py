"""Post Landmark's results on a GitHub pull request.

Each fix Landmark has proven in a browser becomes a review comment with a GitHub
"suggestion" block on the exact lines, so a reviewer accepts it with one click: that
click is the approval. Problems without a proven fix are listed in the review body.

Uses the token GitHub Actions provides (GITHUB_TOKEN, with pull-requests: write). The
token is sent only to api.github.com and never printed.
"""

import http.client
import json
import os
from pathlib import Path
import re

API = "api.github.com"


class GitHubError(RuntimeError):
    pass


def _request(method, path, body=None, token=None):
    token = token or os.environ.get("GITHUB_TOKEN", "")
    if not token:
        raise GitHubError("GITHUB_TOKEN is not set.")
    connection = http.client.HTTPSConnection(API, timeout=30)
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
               "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "landmark-a11y"}
    try:
        payload = json.dumps(body).encode() if body is not None else None
        if payload is not None:
            headers["Content-Type"] = "application/json"
        connection.request(method, path, payload, headers)
        response = connection.getresponse()
        data = response.read(8 * 1024 * 1024)
        if response.status >= 300:
            raise GitHubError(f"GitHub {method} {path.split('?')[0]} returned HTTP {response.status}")
        return json.loads(data) if data else None
    finally:
        connection.close()


def diff_lines(patch):
    """Lines on the new side of a file's patch, where GitHub allows review comments."""
    lines, current = set(), None
    for row in (patch or "").splitlines():
        hunk = re.match(r"@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@", row)
        if hunk:
            current = int(hunk[1])
            continue
        if current is None or row.startswith("-"):
            continue
        if row.startswith("\\"):
            continue
        lines.add(current)
        current += 1
    return lines


def pull_request_from_event(path=None):
    """(repository, number, head commit) for the pull request this workflow runs on, or None."""
    path = path or os.environ.get("GITHUB_EVENT_PATH")
    if not path or not Path(path).is_file():
        return None
    event = json.loads(Path(path).read_text())
    pull = event.get("pull_request")
    if not pull:
        return None
    return event["repository"]["full_name"], pull["number"], pull["head"]["sha"]


def comments_for(edits, results, changed):
    """Review comments for the proven edits that fall on lines this pull request changed."""
    comments, left = [], []
    for edit in edits:
        path = os.path.relpath(edit["file"]) if edit["file"] else None
        lines = changed.get(path, set())
        span = range(edit["start"], edit["end"] + 1)
        why = [item["finding"] for item in results if item["file"] and os.path.relpath(item["file"]) == path
               and item["line"] in span]
        reasons = "\n".join(f"- **{finding['title']}** ([WCAG {finding['rule']['criterion']}]({finding['rule']['url']})). "
                            f"{finding['detail']}" for finding in why[:5]) or "- An accessibility fix Landmark proved in Chromium."
        body = (f"**Landmark** found this and proved the fix in a fresh browser:\n\n{reasons}\n\n"
                "```suggestion\n" + "\n".join(edit["lines"]) + "\n```")
        if path and all(line in lines for line in span):
            comment = {"path": path, "line": edit["end"], "side": "RIGHT", "body": body}
            if edit["end"] > edit["start"]:
                comment.update(start_line=edit["start"], start_side="RIGHT")
            comments.append(comment)
        else:
            left.append(edit)
    return comments, left


def _example(finding):
    """The element's opening tag with the attribute a person has to fill in, when Landmark knows which one."""
    suggestion = finding.get("suggestion") or {}
    tag = (finding.get("where") or "").strip()
    if not (suggestion.get("needsInput") and suggestion.get("attribute") and tag.startswith("<") and tag.endswith(">")):
        return None
    end = -2 if tag.endswith("/>") else -1
    return f'{tag[:end].rstrip()} {suggestion["attribute"]}="WHAT IT DOES"{tag[end:]}'


def person_comments(results, changed):
    """One comment on each changed line with problems only a person can fix: why, and what to write."""
    lines = {}
    for item in results:
        if item.get("fixed") or not item.get("file") or not item.get("line"):
            continue
        path = os.path.relpath(item["file"])
        if item["line"] in changed.get(path, set()):
            lines.setdefault((path, item["line"]), []).append(item["finding"])
    comments = []
    for (path, line), findings in lines.items():
        parts, seen = [], set()
        for finding in findings:
            if finding["key"] in seen:
                continue
            seen.add(finding["key"])
            example = _example(finding)
            # With an example the person edits the line; the app's "type it here" advice doesn't apply on GitHub.
            summary = None if example else (finding.get("suggestion") or {}).get("summary")
            advice = " ".join(part for part in (finding.get("person"), summary) if part)
            part = f"- **{finding['title']}** ([WCAG {finding['rule']['criterion']}]({finding['rule']['url']})). {advice}"
            if example:
                part += f" Add its name to this tag on the line, saying what it does, then commit:\n\n  ```html\n  {example}\n  ```\n"
            parts.append(part)
        comments.append({"path": path, "line": line, "side": "RIGHT", "body":
                         "**Landmark** can't fix this without guessing, so it needs you:\n\n" + "\n".join(parts)
                         + "\n\nWhen you push, Landmark checks it again."})
    return comments


def review(markdown, edits, results, *, token=None, event_path=None):
    """Post one review on the current pull request. Returns the number of suggestion comments."""
    found = pull_request_from_event(event_path)
    if not found:
        raise GitHubError("This isn't running on a pull request, so there is nothing to review.")
    repository, number, head = found
    files = _request("GET", f"/repos/{repository}/pulls/{number}/files?per_page=100", token=token) or []
    changed = {item["filename"]: diff_lines(item.get("patch")) for item in files}
    comments, left = comments_for(edits, results, changed)
    suggested = len(comments)
    comments += person_comments(results, changed)
    body = markdown
    if left:
        body += (f"\n{len(left)} more proven fix{'es are' if len(left) != 1 else ' is'} on lines this pull request "
                 "didn't change. Run `landmark check --suggestions` locally to apply them.\n")
    _request("POST", f"/repos/{repository}/pulls/{number}/reviews", {
        "commit_id": head, "event": "COMMENT", "body": body, "comments": comments[:50]}, token=token)
    return min(suggested, 50)
