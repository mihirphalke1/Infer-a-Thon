"""Is the name true? Checks that a page's words match what they describe, with Superlinked SIE.

Checkers ask whether an image, link, field or section has a name. This asks whether
the name is right: a photo of shoes described as "Free delivery", a link called
"Pricing" that goes to /login, a field labelled "Email" whose code says it's a phone
number, a heading that doesn't describe its section.

How:
- Pictures: SigLIP (Encode, text and images in one space) compares each picture with
  every description on the page. A description is doubted only when the picture is a
  clearly better match for another description than for its own.
- Links, labels and headings: Arctic embeddings (Encode) find names that fit another
  link's address, field or section better than their own; the Qwen3 reranker (Score)
  must then agree before anything is reported.
- A better description for a doubted picture is drafted by a vision model on SIE
  (Generate) and kept only if SigLIP agrees it matches the picture better.

Nothing here edits the page. A person decides. Without SIE every check abstains.
"""

from base64 import b64decode
from concurrent.futures import ThreadPoolExecutor
import math
import os
import re
import threading
from urllib.parse import urlsplit

from . import sie
from .rules import RULES
from .suggest import _field_words, _page_words

PICTURES = "google/siglip-so400m-patch14-384"
TEXT = "Snowflake/snowflake-arctic-embed-l-v2.0"
RERANK = "Qwen/Qwen3-Reranker-0.6B"
VISION = "Qwen/Qwen3.8-27B-FP8"

# Calibrated with the swap test on 24 real sites (landmark/swaptest.py, evaluation/swap.json). At 0.08,
# 14 of 218 untouched pictures were flagged; by eye, 10 of those were real mistakes the sites shipped.
PICTURE_MARGIN = 0.08
PICTURE_OWN = None  # no cap on how well the own description fits: a cap only lost real mistakes
DRAFT_MARGIN = 0.03  # how much better a drafted description must fit than the current one
TEXT_MARGIN = 0.06
RERANK_MARGIN = 0.15
ICONS = 4  # icon buttons named from their picture on one page: each takes a Generate and two Encode calls
_ITEM_ACTION = re.compile(r"\b(wishlist|cart|favou?rites?|save|like|share|delete|remove|edit|play|download|compare)\b", re.I)
# What SigLIP weighs a drafted icon name against: the common jobs of icon buttons.
ICON_JOBS = ("search", "open the menu", "close", "shopping cart", "add to wishlist", "share", "account",
             "settings", "play", "next", "previous", "delete", "edit", "download", "notifications", "help", "pay")

_GENERIC = re.compile(r"^(read|learn|see|view|find out|discover|explore|shop|click|tap|go|more|here|details?|continue|"
                      r"next|previous|back|home|menu|open|close|start|get started|sign (in|up)|log ?in|buy|order|book)\b", re.I)

COLLECT = r"""(limits) => {
    const squash = value => (value || '').replace(/\s+/g, ' ').trim();
    const text = element => squash(element.innerText || element.textContent);
    const snippet = element => {
        const tag = element.outerHTML;
        const end = tag.indexOf('>');
        return (end === -1 ? tag : tag.slice(0, end + 1)).slice(0, 160);
    };
    const order = new Map();
    const counts = {};
    for (const element of document.querySelectorAll('*')) {
        const tag = element.localName;
        counts[tag] = (counts[tag] || 0) + 1;
        order.set(element, counts[tag] - 1);
    }
    const identify = element => ({tag: element.localName, tagIndex: order.get(element), snippet: snippet(element)});
    const shown = element => element.checkVisibility({visibilityProperty: true}) && !element.closest('[aria-hidden="true"]');

    const images = [...document.querySelectorAll('img[alt]')]
        .filter(element => squash(element.alt).length >= 3 && shown(element))
        .map(element => ({element, box: element.getBoundingClientRect()}))
        .filter(({box}) => box.width >= 48 && box.height >= 48)
        .sort((a, b) => b.box.width * b.box.height - a.box.width * a.box.height)
        .slice(0, limits.images)
        .map(({element, box}) => ({...identify(element), alt: squash(element.alt).slice(0, 200),
                                   loaded: element.complete && element.naturalWidth > 0, size: [Math.round(box.width), Math.round(box.height)]}));

    const links = [...document.querySelectorAll('a[href]')].filter(shown).map(element => {
        const name = squash(element.getAttribute('aria-label')) || squash([text(element), ...[...element.querySelectorAll('img[alt]')].map(image => image.alt)].join(' '));
        return {...identify(element), name: name.slice(0, 100), href: element.href};
    }).filter(link => link.name.length >= 3 && /^https?:/.test(link.href)).slice(0, limits.links);

    const fields = [...document.querySelectorAll('input, select, textarea')]
        .filter(element => shown(element) && !['hidden', 'submit', 'reset', 'button', 'image', 'checkbox', 'radio'].includes(element.type))
        .map(element => ({...identify(element), type: element.type, name: element.getAttribute('name') || '', id: element.id || '',
                          autocomplete: element.getAttribute('autocomplete') || '',
                          label: squash(element.getAttribute('aria-label')) || squash([...(element.labels || [])].map(label => label.textContent).join(' '))}))
        .filter(field => field.label).slice(0, limits.fields);

    const level = element => element.getAttribute('aria-level') ? +element.getAttribute('aria-level') : +(element.localName[1] || 2);
    const headings = [...document.querySelectorAll('h2, h3, h4, [role="heading"]')].filter(element => shown(element) && text(element));
    const sections = [];
    for (const heading of headings.slice(0, limits.sections)) {
        const parts = [];
        let length = 0;
        const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT);
        walker.currentNode = heading;
        let node = walker.nextNode();
        while (node && heading.contains(node)) node = walker.nextNode();
        for (; node && length < 500; node = walker.nextNode()) {
            if (node.nodeType === 1 && node.matches('h1, h2, h3, h4, h5, h6, [role="heading"]') && level(node) <= level(heading)) break;
            if (node.nodeType === 3 && node.parentElement && !['SCRIPT', 'STYLE'].includes(node.parentElement.tagName)) {
                const words = squash(node.textContent);
                if (words) { parts.push(words); length += words.length; }
            }
        }
        const body = parts.join(' ').slice(0, 500);
        if (body.length >= 60) sections.push({...identify(heading), heading: text(heading).slice(0, 120), body});
    }
    // Buttons drawn only as an icon, with nothing for a screen reader to say: SIE names them from the picture.
    const card = element => {
        for (let node = element.parentElement, level = 0; node && node !== document.body && level < 5; node = node.parentElement, level += 1) {
            if (node.matches('main, body, [role="main"]') || node.querySelectorAll('button, a[href]').length > 6) break;
            const heading = node.querySelector('h2, h3, h4, h5, h6');
            if (heading && text(heading)) return text(heading).slice(0, 80);
        }
        return '';
    };
    const icons = [...document.querySelectorAll('button, [role="button"]')]
        .filter(element => shown(element) && !text(element) && !['aria-label', 'aria-labelledby', 'title']
            .some(name => squash(element.getAttribute(name))) && !element.querySelector('img[alt]:not([alt=""])'))
        .map(element => ({element, box: element.getBoundingClientRect()}))
        .filter(({box}) => box.width >= 10 && box.height >= 10 && box.width <= 160 && box.height <= 160)
        .slice(0, limits.icons)
        .map(({element, box}) => ({...identify(element), context: card(element), size: [Math.round(box.width), Math.round(box.height)]}));
    return {images, links, fields, sections, icons};
}"""


def _blank(jpeg, size):
    """Whether a capture is an empty placeholder. A flat colour compresses to almost nothing: on 24 real
    sites every empty capture stayed under 0.022 bytes a pixel (after the ~700-byte header) and every
    real picture was above 0.038."""
    return len(jpeg) - 700 < 0.03 * max(size[0] * size[1], 1)


def _picture(page, image, size):
    """The image as people see it, waiting once for pictures that fade in after they scroll into view."""
    jpeg = image.screenshot(type="jpeg", quality=80, timeout=3000, animations="disabled")
    if _blank(jpeg, size):
        page.wait_for_timeout(600)
        jpeg = image.screenshot(type="jpeg", quality=80, timeout=3000, animations="disabled")
    return None if _blank(jpeg, size) else jpeg


def collect(page, *, live=False, images=24, deadline=None):
    """Read the names to check, and take a picture of each image when it has loaded."""
    from playwright.sync_api import Error

    # Pictures are checked on a team's own pasted page too: one that didn't load is skipped below.
    limits = {"images": images, "links": 300, "fields": 80, "sections": 40, "icons": ICONS}
    found = page.evaluate(COLLECT, limits)
    from base64 import b64encode
    from time import monotonic
    icons = []
    for item in found.get("icons") or []:  # before fixed headers are hidden below: icons often sit in them
        if deadline and monotonic() > deadline:
            break
        try:
            png = page.locator(item["tag"]).nth(item["tagIndex"]).screenshot(type="png", timeout=2000, animations="disabled")
        except Error:
            continue
        if len(png) > 400:  # an icon that didn't draw is a few hundred bytes of one colour
            icons.append({**item, "jpeg": b64encode(png).decode("ascii"), "format": "png"})
    found["icons"] = icons
    pictures = []
    if found["images"]:  # Headers and banners that stay on screen would end up in the picture.
        page.evaluate("""() => { for (const element of document.querySelectorAll('body *')) {
            if (['fixed', 'sticky'].includes(getComputedStyle(element).position)) {
                element.dataset.landmarkHidden = element.style.visibility; element.style.visibility = 'hidden'; } } }""")
    for item in found["images"]:
        if deadline and monotonic() > deadline:
            break
        if not item.pop("loaded"):
            continue
        try:
            png = _picture(page, page.locator("img").nth(item["tagIndex"]), item["size"])
        except Error:
            continue
        if png is None:  # still blank: a picture that fades in or loads late, and nothing to judge yet
            continue
        pictures.append({**item, "jpeg": b64encode(png).decode("ascii")})
    if found["images"]:
        page.evaluate("""() => { for (const element of document.querySelectorAll('[data-landmark-hidden]')) {
            element.style.visibility = element.dataset.landmarkHidden; delete element.dataset.landmarkHidden; } }""")
    found["images"] = pictures
    return found


def _unit(vector):
    length = math.sqrt(sum(value * value for value in vector)) or 1.0
    return [value / length for value in vector]


def _cosine(first, second):
    return sum(a * b for a, b in zip(first, second))


def _finding(kind, key, title, detail, person, where, suggestion=None, **evidence):
    finding = {"key": key, "kind": kind, "title": title, "detail": detail, "person": person, "where": where,
               "rule": RULES[kind], "source": "truth", "evidence": evidence}
    if suggestion:
        finding["suggestion"] = suggestion
    return finding


def _mismatches(own_texts, candidates, vectors_own, vectors_candidates, own_index, margin):
    """For each item, the best other candidate when it fits clearly better than the item's own."""
    found = []
    for item, vector in enumerate(vectors_own):
        mine = own_index[item]
        scores = [_cosine(vector, other) for other in vectors_candidates]
        own = scores[mine]
        best = max((index for index in range(len(scores)) if index != mine and candidates[index] != candidates[mine]),
                   key=lambda index: scores[index], default=None)
        if best is not None and scores[best] - own >= margin:
            found.append((item, best, own, scores[best]))
    return found


def _confirm(query, own, other):
    """Ask the reranker whether ``other`` fits ``query`` clearly better than ``own``."""
    scores, _ = sie.score(RERANK, query, [own, other], timeout=60)
    return scores[1] - scores[0] >= RERANK_MARGIN, scores


class Judge:
    """One page's truth check. ``calls`` counts SIE requests, so reports can say what was used."""

    def __init__(self, experimental=False):
        self.experimental = experimental
        self.calls = {"encode": 0, "score": 0, "generate": 0}
        self.checked = {"images": 0, "links": 0, "fields": 0, "sections": 0, "icons": 0}
        self._lock = threading.Lock()  # the checks run in parallel threads
        self.unconfirmed = 0

    def _count(self, kind):
        with self._lock:
            self.calls[kind] += 1

    def _encode(self, model, items, *, is_query=False):
        self._count("encode")
        if model == PICTURES and items and isinstance(items[0], dict):
            body = {"items": items}
            response, _ = sie.call(f"/v1/encode/{model}", body, timeout=120)
            return [_unit(item["dense"]["values"] if isinstance(item["dense"], dict) else item["dense"])
                    for item in response["items"]]
        vectors, _ = sie.encode(model, items, is_query=is_query)
        return [_unit(vector) for vector in vectors]

    def _both(self, first, second):
        """Two encodes, one after the other: the four checks already run side by side, and more at once
        than that makes SIE Serverless answer "busy"."""
        return first(), second()

    def _scores(self, triples):
        """Rerank several (name, own, other) triples, three at a time (SIE Serverless turns away more as busy).
        One that fails is treated as not confirmed: Landmark abstains on that name rather than guess."""
        def one(triple):
            try:
                return self._score(*triple)
            except (sie.SIEError, KeyError, TypeError, ValueError, IndexError):
                with self._lock:
                    self.unconfirmed += 1
                return False, []

        if not triples:
            return []
        with ThreadPoolExecutor(max_workers=3) as pool:
            return list(pool.map(one, triples))

    def _score(self, query, own, other):
        self._count("score")
        return _confirm(query, own, other)

    def pictures(self, images):
        """Pictures whose description fits another picture on the page clearly better."""
        images = [image for image in images if image.get("jpeg") and not _blank(b64decode(image["jpeg"]),
                                                                              image.get("size") or (1, 1))]
        alts = sorted({image["alt"] for image in images})
        if len(images) < 2 or len(alts) < 2:
            return []
        self.checked["images"] = len(images)
        picture_vectors = self._encode(PICTURES, [{"images": [{"data": image["jpeg"], "format": image.get("format", "jpeg")}]}
                                                   for image in images])
        alt_vectors = self._encode(PICTURES, [{"text": alt} for alt in alts])
        index = {alt: number for number, alt in enumerate(alts)}
        found = []
        for (item, best, own, other) in _mismatches(alts, alts, picture_vectors, alt_vectors,
                                                    [index[image["alt"]] for image in images], PICTURE_MARGIN):
            if PICTURE_OWN is not None and own >= PICTURE_OWN:
                continue
            image = images[item]
            found.append(_finding("truth-image", f'truth-image:{image["tag"]}:{image["tagIndex"]}',
                                  "An image’s description doesn’t match the picture",
                                  f"It’s described as “{image['alt'][:80]}”, but the picture looks more like what another "
                                  f"image on the page is described as (“{alts[best][:60]}”). A blind visitor is told the wrong thing.",
                                  "A person should look at the picture and correct its description.", image["snippet"],
                                  own=round(own, 3), better=round(other, 3), model=PICTURES, picture=image["jpeg"]))
        return found

    def draft(self, finding, image):
        """Ask a vision model for a description, and keep it only if SigLIP agrees it fits better."""
        self._count("generate")
        response, _ = sie.call("/v1/chat/completions", {
            "model": VISION, "max_tokens": 40, "temperature": 0,
            "messages": [{"role": "user", "content": [
                {"type": "text", "text": "Write alt text for this image on a web page: what it shows, in under 15 words. "
                                         "No quotes, no 'image of'. Reply with the alt text only."},
                {"type": "image_url", "image_url": {"url": f"data:image/{image.get('format', 'jpeg')};base64," + image["jpeg"]}}]}]},
            timeout=90)
        words = " ".join(str(response["choices"][0]["message"]["content"]).split()).strip(" \"'.")[:150]
        if not words:
            return None
        [picture] = self._encode(PICTURES, [{"images": [{"data": image["jpeg"], "format": image.get("format", "jpeg")}]}])
        current, proposed = self._encode(PICTURES, [{"text": image["alt"]}, {"text": words}])
        better = _cosine(picture, proposed) - _cosine(picture, current)
        if better <= DRAFT_MARGIN:
            return None
        return {"value": words, "canApply": False, "check": True, "attribute": "alt",
                "basis": f"a description {VISION.split('/')[-1]} wrote from the picture, which SigLIP rates a better match",
                "summary": f"Describe it as “{words}”, after checking it’s right."}

    def icons(self, icons):
        """Name icon buttons from their picture: the vision model drafts a name, and SigLIP must agree that
        it fits the picture better than every other common job for a button. Otherwise Landmark stays quiet."""
        named = {}
        self.checked["icons"] = len(icons)
        for icon in icons:
            self._count("generate")
            where = f" It sits in a part of the page headed “{icon['context']}”." if icon.get("context") else ""
            response, _ = sie.call("/v1/chat/completions", {
                "model": VISION, "max_tokens": 12, "temperature": 0,
                "messages": [{"role": "user", "content": [
                    {"type": "text", "text": "This is an icon button on a web page, with no words on it." + where +
                                             " What happens when someone presses it? Reply with a button name of 1 to 4 words, "
                                             "such as Add to wishlist or Open menu. Reply with the name only."},
                    {"type": "image_url", "image_url": {"url": "data:image/png;base64," + icon["jpeg"]}}]}]},
                timeout=90)
            label = " ".join(str(response["choices"][0]["message"]["content"]).split()).strip(" \"'.")[:40]
            if not label or len(label.split()) > 5:
                continue
            others = [job for job in ICON_JOBS if not set(job.split()) & set(label.lower().split())]
            [picture] = self._encode(PICTURES, [{"images": [{"data": icon["jpeg"], "format": "png"}]}])
            vectors = self._encode(PICTURES, [{"text": f"an icon for {words}"} for words in [label, *others]])
            scores = [_cosine(picture, vector) for vector in vectors]
            if scores[0] < max(scores[1:]):
                self.unconfirmed += 1  # the two models disagree, so a person names it
                continue
            name = label[0].upper() + label[1:]
            # Only an action on one item (save, share, delete, play) says which item, from the card it sits in.
            if icon.get("context") and icon["context"].lower() not in name.lower() and _ITEM_ACTION.search(name):
                name = f"{name}: {icon['context']}" if not re.search(r"\b(wishlist|cart|favou?rites?)\b", name, re.I) \
                    else re.sub(r"\b(to|from) (the )?(wishlist|cart|favou?rites?)", rf"{icon['context']} \g<0>", name, count=1)
            named[f'button:{icon["tag"]}:{icon["tagIndex"]}'] = {
                "value": name[:120], "canApply": True, "check": True, "attribute": "aria-label",
                "basis": f"{VISION.split('/')[-1]} named it from the icon, and SigLIP agreed it fits the icon best",
                "summary": f"Name the button “{name[:120]}”, after checking it’s right."}
        return named

    def links(self, links):
        """Links whose words fit another link's address clearly better than their own."""
        usable = []
        for link in links:
            words = _page_words(urlsplit(link["href"]))
            if words and not _GENERIC.match(link["name"]) and len(link["name"].split()) <= 8:
                usable.append({**link, "words": words})
        destinations = sorted({link["words"] for link in usable})
        if len(usable) < 3 or len(destinations) < 3:
            return []
        self.checked["links"] = len(usable)
        index = {words: number for number, words in enumerate(destinations)}
        name_vectors, place_vectors = self._both(lambda: self._encode(TEXT, [link["name"] for link in usable], is_query=True),
                                                 lambda: self._encode(TEXT, destinations))
        found = []
        doubts = _mismatches(destinations, destinations, name_vectors, place_vectors,
                             [index[link["words"]] for link in usable], TEXT_MARGIN)[:12]
        verdicts = self._scores([(usable[item]["name"], usable[item]["words"], destinations[best])
                                 for item, best, _, _ in doubts])
        for (item, best, own, other), (agreed, scores) in zip(doubts, verdicts):
            link = usable[item]
            if not agreed:
                continue
            found.append(_finding("truth-link", f'truth-link:{link["tag"]}:{link["tagIndex"]}',
                                  "A link’s words don’t match where it goes",
                                  f"It says “{link['name'][:60]}” but goes to “{link['words']}”. Its words fit another link’s page "
                                  f"(“{destinations[best]}”) better.",
                                  "A person should check where this link should go, or what it should say.", link["snippet"],
                                  own=round(own, 3), better=round(other, 3), rerank=[round(value, 3) for value in scores]))
        return found

    def fields(self, fields):
        """Labels that contradict what the field's own code says it's for."""
        usable = []
        for field in fields:
            words = " ".join(part for part in (field["autocomplete"] if field["autocomplete"] not in ("on", "off") else "",
                                               _field_words(field["name"]) or _field_words(field["id"])) if part).strip()
            if words:
                usable.append({**field, "words": words})
        found = []
        for field in usable:  # The browser's own types are certain: no model needed.
            label = field["label"].lower()
            clash = (("mail" in label and field["type"] in ("tel", "number", "password"))
                     or (re.search(r"phone|mobile|tel\b", label) and field["type"] in ("email", "password"))
                     or ("password" in label and field["type"] in ("email", "tel", "number")))
            if clash:
                found.append(_finding("truth-label", f'truth-label:{field["tag"]}:{field["tagIndex"]}',
                                      "A field’s label says one thing and its code another",
                                      f"It’s labelled “{field['label'][:60]}”, but it’s a {field['type']} field, so phones show the wrong "
                                      "keyboard and password managers fill in the wrong thing.",
                                      "A person should fix the label or the field type.", field["snippet"], type=field["type"]))
        places = sorted({field["words"] for field in usable})
        self.checked["fields"] = len(usable)
        if self.experimental and len(usable) >= 3 and len(places) >= 3:  # swapped labels: not yet measured
            index = {words: number for number, words in enumerate(places)}
            label_vectors, place_vectors = self._both(
                lambda: self._encode(TEXT, [field["label"] for field in usable], is_query=True),
                lambda: self._encode(TEXT, places))
            clashed = {finding["key"] for finding in found}
            doubts = [doubt for doubt in _mismatches(places, places, label_vectors, place_vectors,
                                                     [index[field["words"]] for field in usable], TEXT_MARGIN)[:8]
                      if f'truth-label:{usable[doubt[0]]["tag"]}:{usable[doubt[0]]["tagIndex"]}' not in clashed]
            verdicts = self._scores([(usable[item]["label"], usable[item]["words"], places[best])
                                     for item, best, _, _ in doubts])
            for (item, best, own, other), (agreed, scores) in zip(doubts, verdicts):
                field = usable[item]
                key = f'truth-label:{field["tag"]}:{field["tagIndex"]}'
                if agreed:
                    found.append(_finding("truth-label", key, "A field’s label doesn’t match the field",
                                          f"It’s labelled “{field['label'][:60]}”, but the code calls it “{field['words']}”, which fits "
                                          f"another field (“{places[best]}”) better. The labels may have been swapped.",
                                          "A person should check that each label sits on the right field.", field["snippet"],
                                          own=round(own, 3), better=round(other, 3), rerank=[round(value, 3) for value in scores]))
        return found

    def sections(self, sections):
        """Headings that describe another section of the page better than their own."""
        if len(sections) < 3:
            return []
        self.checked["sections"] = len(sections)
        heading_vectors, body_vectors = self._both(
            lambda: self._encode(TEXT, [section["heading"] for section in sections], is_query=True),
            lambda: self._encode(TEXT, [section["body"] for section in sections]))
        bodies = [section["body"] for section in sections]
        found = []
        doubts = _mismatches(bodies, bodies, heading_vectors, body_vectors, list(range(len(sections))), TEXT_MARGIN)[:8]
        verdicts = self._scores([(sections[item]["heading"], sections[item]["body"], sections[best]["body"])
                                 for item, best, _, _ in doubts])
        for (item, best, own, other), (agreed, scores) in zip(doubts, verdicts):
            section = sections[item]
            if agreed:
                found.append(_finding("truth-heading", f'truth-heading:{section["tag"]}:{section["tagIndex"]}',
                                      "A heading doesn’t describe its section",
                                      f"“{section['heading'][:60]}” fits the section under “{sections[best]['heading'][:60]}” better than "
                                      "its own. People who jump between headings land in the wrong place.",
                                      "A person should check the heading matches what follows it.", section["snippet"],
                                      own=round(own, 3), better=round(other, 3), rerank=[round(value, 3) for value in scores]))
        return found


def check(observed, *, drafts=3, experimental=None):
    """Run every truth check that has something to check. Returns (findings, summary)."""
    names = (observed or {}).get("truth")
    if not names:
        return [], None
    if experimental is None:
        experimental = os.environ.get("LANDMARK_TRUTH_EXPERIMENTAL") == "1"
    if sie.target() is None:
        return [], {"status": "abstained", "reason": "SIE isn’t set up."}
    judge = Judge(experimental=experimental)
    found, failed = [], []
    # Pictures, and labels that contradict their field's type, are on. The swap test showed the link and
    # heading checks flag too many correct names (4.6% of real links, 18% of real headings), so they run
    # only when asked for (LANDMARK_TRUTH_EXPERIMENTAL=1), for measuring, not in reports.
    steps = (("images", judge.pictures), ("fields", judge.fields))
    if experimental:
        steps += (("links", judge.links), ("sections", judge.sections))

    def attempt(step, *arguments):
        try:
            return step(*arguments)
        except (sie.SIEError, KeyError, TypeError, ValueError, IndexError):
            return None

    # The four checks don't depend on each other, and each waits on the network, so they run side by side.
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda pair: attempt(pair[1], names.get(pair[0]) or []), steps))
        for (name, _), result in zip(steps, results):
            if result is None:
                failed.append(name)
            else:
                found.extend(result)
        pictures = {f'truth-image:{image["tag"]}:{image["tagIndex"]}': image for image in names.get("images") or []}
        icons = names.get("icons") or []
        named = pool.submit(attempt, judge.icons, icons) if icons else None
        wrong = [finding for finding in found if finding["kind"] == "truth-image"][:drafts]
        for finding, suggestion in zip(wrong, pool.map(lambda finding: attempt(judge.draft, finding, pictures[finding["key"]]),
                                                        wrong)):
            if suggestion:
                finding["suggestion"] = suggestion
        named = named.result() if named else {}
        if named is None:
            failed.append("icons")
    summary = {"status": "checked" if not failed else "partial", "checked": judge.checked, "calls": judge.calls,
               "experimental": experimental,
               "models": {"pictures": PICTURES, "text": TEXT, "rerank": RERANK, "vision": VISION},
               "failed": failed, "unconfirmed": judge.unconfirmed, "found": len(found),
               "picturesSeen": len(names.get("images") or []), "named": named or {}}
    return found, summary


def main_title(choose):
    """Which visible heading best says what the page is about, asked of SIE's reranker against the page's
    own title. Returns (heading, score), or None when SIE isn't there, so the largest heading stands."""
    candidates = [text for text in (choose or {}).get("candidates") or [] if isinstance(text, str) and text.strip()]
    if sie.target() is None or len(candidates) < 2 or not (choose or {}).get("title"):
        return None
    try:
        scores, _ = sie.score(RERANK, f"The main heading of a web page titled “{choose['title']}”", candidates, timeout=60)
    except (sie.SIEError, KeyError, TypeError, ValueError):
        return None
    best = max(range(len(candidates)), key=lambda index: scores[index])
    return candidates[best], scores[best]
