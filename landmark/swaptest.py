"""The swap test: does the truth check notice a name that lies?

Nobody has a list of real pages with wrong descriptions marked by hand, so we make one
without writing any answers ourselves. Take the real names on real pages, then:

- leave them as they are, and count what the check reports. These are not all false
  alarms: real sites ship wrong descriptions, so each one reported is looked at by a
  person and recorded in evaluation/swap-review.json;
- swap names between elements of the same kind on the same page, and count how many of
  the swapped names it catches;
- for pictures, also give each one a description from another website.

Pages are collected with ``python -m landmark.swaptest collect URL...`` into a folder
outside the repository, because they are copies of other people's sites. Then
``python -m landmark.swaptest run FOLDER`` prints the scores; ``--record`` saves them
to evaluation/swap.json. The picture margin in truth.py was chosen from the curve this
reports for every margin and from the reviewed pictures; the scores for each half of the
sites show the choice isn't fitted to a few pages. Pictures that never loaded (blank
captures) are left out.
"""

import argparse
from base64 import b64decode
import json
from pathlib import Path
import random
import sys
from urllib.parse import urlsplit

from . import paths, sie, truth
from .suggest import _page_words

RECORD = paths.ROOT / "evaluation" / "swap.json"


def collect(urls, folder):
    from . import sandbox

    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    for url in urls:
        name = urlsplit(url).hostname
        target = folder / f"{name}.json"
        if target.exists():
            continue
        try:
            fetched = sandbox.fetch(url)
        except sandbox.FetchError as exc:
            print(f"{url}: {exc}", file=sys.stderr)
            continue
        names = (fetched.get("observed") or {}).get("truth") or {}
        target.write_text(json.dumps({"url": url, "truth": names}))
        print(f"{url}: {len(names.get('images') or [])} pictures, {len(names.get('links') or [])} links, "
              f"{len(names.get('sections') or [])} headings")


SWAPS = 6  # names swapped on each page; the rest stay as they are


def _swap(names, rng, distinct=lambda first, second: first != second):
    """Swap a few names between elements on one page. Returns the new names and which ones changed."""
    chosen = rng.sample(range(len(names)), min(SWAPS, len(names)))
    if len(chosen) < 2:
        return list(names), set()
    order = _derange(len(chosen), rng)
    swapped = list(names)
    for position, index in enumerate(chosen):
        swapped[index] = names[chosen[order[position]]]
    return swapped, {index for index in chosen if distinct(swapped[index], names[index])}


def _derange(count, rng):
    order = list(range(count))
    for _ in range(100):
        rng.shuffle(order)
        if all(index != value for index, value in enumerate(order)):
            return order
    return order[1:] + order[:1]


def _patiently(step, tries=8):
    """The benchmark sends hundreds of requests; wait out a model that is scaling up."""
    import time
    for attempt in range(tries):
        try:
            return step()
        except sie.SIEError:
            if attempt == tries - 1:
                raise
            time.sleep(5 * (attempt + 1))


class Vectors:
    """Embeddings, computed once per text or picture, and kept on disk between runs."""

    def __init__(self, folder=None):
        self.judge = truth.Judge()
        self.file = Path(folder) / "vectors.cache.json" if folder else None
        self.cache = {}
        if self.file and self.file.exists():
            self.cache = {tuple(json.loads(key)): value for key, value in json.loads(self.file.read_text()).items()}

    def save(self):
        if self.file:
            self.file.write_text(json.dumps({json.dumps(list(key)): value for key, value in self.cache.items()}))

    def texts(self, model, texts, *, is_query=False):
        missing = [text for text in dict.fromkeys(texts) if (model, is_query, text) not in self.cache]
        for start in range(0, len(missing), 64):
            chunk = missing[start:start + 64]
            if model == truth.PICTURES:
                vectors = _patiently(lambda: self.judge._encode(model, [{"text": text} for text in chunk]))
            else:
                vectors = _patiently(lambda: self.judge._encode(model, chunk, is_query=is_query))
            self.save()
            self.cache.update({(model, is_query, text): vector for text, vector in zip(chunk, vectors)})
        return [self.cache[(model, is_query, text)] for text in texts]

    def pictures(self, images):
        missing = [image for image in images if ("picture", image["jpeg"][:200], image["jpeg"][-200:]) not in self.cache]
        for start in range(0, len(missing), 6):
            chunk = missing[start:start + 6]
            vectors = _patiently(lambda: self.judge._encode(
                truth.PICTURES, [{"images": [{"data": image["jpeg"], "format": "jpeg"}]} for image in chunk]))
            for image, vector in zip(chunk, vectors):
                self.cache[("picture", image["jpeg"][:200], image["jpeg"][-200:])] = vector
        return [self.cache[("picture", image["jpeg"][:200], image["jpeg"][-200:])] for image in images]


def _flags(own_vectors, names, candidate_vectors, candidates, margin, own_max=None):
    """Which items the rule doubts, given each item's name and the page's candidate names."""
    index = {name: number for number, name in enumerate(candidates)}
    flagged = set()
    for item, best, own, other in truth._mismatches(candidates, candidates, own_vectors, candidate_vectors,
                                                    [index[name] for name in names], margin):
        if own_max is None or own < own_max:
            flagged.add(item)
    return flagged


def _pictures(pages, vectors, margin, own_max, rng, foreign):
    scores = {"items": 0, "original": 0, "swapped": 0, "caught": 0, "foreign": 0, "foreignCaught": 0}
    for page in pages:
        images = [image for image in page["truth"].get("images") or [] if image.get("jpeg")
                  and not truth._blank(b64decode(image["jpeg"]), image.get("size") or (1, 1))]
        if len(images) < 2 or len({image["alt"] for image in images}) < 2:
            continue
        pictures = vectors.pictures(images)
        alts = [image["alt"] for image in images]
        scores["items"] += len(images)
        candidates = sorted(set(alts))
        scores["original"] += len(_flags(pictures, alts, vectors.texts(truth.PICTURES, candidates), candidates, margin, own_max))
        swapped, changed = _swap(alts, rng)
        flags = _flags(pictures, swapped, vectors.texts(truth.PICTURES, candidates), candidates, margin, own_max)
        scores["swapped"] += len(changed)
        scores["caught"] += len(flags & changed)
        outsiders = [alt for alt in foreign if alt not in set(alts)]
        if outsiders:
            planted = {item: rng.choice(outsiders) for item in rng.sample(range(len(alts)), max(1, len(alts) // 4))}
            mixed = [planted.get(item, alts[item]) for item in range(len(alts))]
            pool = sorted(set(mixed))
            flags = _flags(pictures, mixed, vectors.texts(truth.PICTURES, pool), pool, margin, own_max)
            scores["foreign"] += len(planted)
            scores["foreignCaught"] += len(flags & set(planted))
    return scores


def _texts(pages, vectors, kind, rng, margin, confirm):
    """Links (name against address words) and headings (heading against section text)."""
    scores = {"items": 0, "original": 0, "swapped": 0, "caught": 0}
    for page in pages:
        if kind == "links":
            items = []
            for link in page["truth"].get("links") or []:
                words = _page_words(urlsplit(link["href"]))
                if words and not truth._GENERIC.match(link["name"]) and len(link["name"].split()) <= 8:
                    items.append((link["name"], words))
        else:
            items = [(section["heading"], section["body"]) for section in page["truth"].get("sections") or []]
        targets = sorted({target for _, target in items})
        if len(items) < 3 or len(targets) < 3:
            continue
        scores["items"] += len(items)
        target_vectors = vectors.texts(truth.TEXT, targets)
        index = {target: number for number, target in enumerate(targets)}

        def judged(names):
            name_vectors = vectors.texts(truth.TEXT, names, is_query=True)
            found = set()
            for item, best, own, other in truth._mismatches(targets, targets, name_vectors, target_vectors,
                                                            [index[target] for _, target in items], margin):
                if not confirm or confirm(names[item], items[item][1], targets[best]):
                    found.add(item)
            return found

        names = [name for name, _ in items]
        scores["original"] += len(judged(names))
        meaning = dict(items)
        swapped, changed = _swap(names, rng, lambda first, second: first != second and meaning[first] != meaning[second])
        scores["swapped"] += len(changed)
        scores["caught"] += len(judged(swapped) & changed)
    return scores


def run(folder, *, seed=7, confirm=True):
    pages = [json.loads(path.read_text()) for path in sorted(Path(folder).glob("*.json")) if path.name != "vectors.cache.json"]
    tune, test = pages[0::2], pages[1::2]
    vectors = Vectors(folder)
    rng = random.Random(seed)
    every_alt = [image["alt"] for page in pages for image in page["truth"].get("images") or [] if image.get("jpeg")]

    def foreign(page_set):
        own = {image["alt"] for page in page_set for image in page["truth"].get("images") or []}
        return [alt for alt in every_alt if alt not in own]

    reranked = {}

    def rerank(query, own, other):
        if (query, own, other) not in reranked:
            vectors.judge.calls["score"] += 1
            reranked[(query, own, other)] = _patiently(lambda: truth._confirm(query, own, other)[0])
        return reranked[(query, own, other)]

    # The picture margin is a choice between catching swaps and flagging untouched pictures. Every
    # margin is reported, so the choice can be checked; the halves show it holds on pages it wasn't chosen on.
    curve = []
    for margin in (0.03, 0.05, 0.08, 0.1, 0.12, 0.15):
        scores = _pictures(pages, vectors, margin, None, random.Random(seed), every_alt)
        curve.append({"margin": margin, **scores})
    vectors.save()
    margin, own_max = truth.PICTURE_MARGIN, truth.PICTURE_OWN
    print(json.dumps({"curve": curve}), file=sys.stderr)
    result = {
        "pages": {"first": [page["url"] for page in tune], "second": [page["url"] for page in test]},
        "pictureRule": {"margin": margin, "ownBelow": own_max},
        "pictures": _pictures(pages, vectors, margin, own_max, random.Random(seed), every_alt),
        "picturesByHalf": {"first": _pictures(tune, vectors, margin, own_max, random.Random(seed), foreign(tune)),
                           "second": _pictures(test, vectors, margin, own_max, random.Random(seed), foreign(test))},
        "pictureCurve": curve,
        "links": _texts(pages, vectors, "links", rng, truth.TEXT_MARGIN, rerank if confirm else None),
        "headings": _texts(pages, vectors, "headings", rng, truth.TEXT_MARGIN, rerank if confirm else None),
        "models": {"pictures": truth.PICTURES, "text": truth.TEXT, "rerank": truth.RERANK},
        "calls": vectors.judge.calls,
        "swapsPerPage": SWAPS,
    }
    vectors.save()
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    gather = commands.add_parser("collect")
    gather.add_argument("folder")
    gather.add_argument("urls", nargs="+")
    measure = commands.add_parser("run")
    measure.add_argument("folder")
    measure.add_argument("--record", action="store_true")
    arguments = parser.parse_args()
    if arguments.command == "collect":
        collect(arguments.urls, arguments.folder)
        return
    if sie.target() is None:
        sys.exit("The swap test needs SIE: set SIE_API_KEY or LANDMARK_SIE_URL.")
    result = run(arguments.folder)
    print(json.dumps(result, indent=2))
    if arguments.record:
        review = RECORD.with_name("swap-review.json")
        if review.exists():
            result["review"] = json.loads(review.read_text())
        RECORD.write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
