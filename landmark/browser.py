"""Read browser semantics with JavaScript disabled in the inspected document."""


class BrowserUnavailable(RuntimeError):
    """The browser could not inspect a fixture safely."""


_FIXTURE_URL = "https://landmark.invalid/fixture"
_HEADERS = {
    "Content-Type": "text/html; charset=utf-8",
    "Content-Security-Policy": (
        "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; "
        "form-action 'none'; frame-ancestors 'none'; sandbox allow-same-origin"
    ),
    "X-Content-Type-Options": "nosniff",
}

_CURRENT_LINK = "li.page-item.active > a"
_DISABLED_TAB = 'a.nav-link.disabled[role="tab"]'

_DOM_INSPECTION = """({currentLinkSelector, disabledTabSelector}) => {
    const all = (root, selector) => [...root.querySelectorAll(selector)];
    const text = element => element.textContent.replace(/\\s+/g, ' ').trim();
    const visible = element => element.getClientRects().length > 0 &&
        getComputedStyle(element).visibility === 'visible';
    const describeInteractive = element => ({
        text: text(element), id: element.id, href: element.getAttribute('href'),
        tabIndex: element.tabIndex, title: element.title,
        role: element.getAttribute('role'), label: element.getAttribute('aria-label'),
        selected: element.getAttribute('aria-selected'),
        disabled: element.getAttribute('aria-disabled'),
        controls: element.getAttribute('aria-controls'),
        pointerEvents: getComputedStyle(element).pointerEvents,
        visible: visible(element),
    });
    const mains = all(document, 'main');
    const main = mains.length === 1 ? mains[0] : null;
    const titles = main ? all(main, 'h1, h2').filter(visible) : [];
    const title = titles.length === 1 ? titles[0] : null;
    const titleStyle = title ? getComputedStyle(title) : null;
    const typography = ['fontFamily', 'fontSize', 'fontWeight', 'lineHeight', 'color',
                        'textAlign', 'marginTop', 'marginBottom'];
    const currentLinks = all(document, currentLinkSelector);
    const currentLink = currentLinks.length === 1 ? currentLinks[0] : null;
    const owner = currentLink?.parentElement;
    const neighbors = owner?.parentElement ? all(owner.parentElement, ':scope > li > a') : [];
    const tabs = all(document, disabledTabSelector);
    const disabledTab = tabs.length === 1 ? tabs[0] : null;
    const tablist = disabledTab?.closest('[role="tablist"]');
    const peerTabs = tablist ? all(tablist, '[role="tab"]').filter(
        item => item.closest('[role="tablist"]') === tablist) : [];
    return {
        heading: {
            title: title ? {tag: title.localName, text: text(title), id: title.id,
                typography: typography.map(property => titleStyle[property])} : null,
            forms: main ? all(main, 'form').length : 0,
            controls: main ? all(main, 'input, select, textarea, button').map(element => ({
                ...describeInteractive(element), tag: element.localName,
                name: element.name, type: element.type,
                nativeDisabled: element.disabled, required: Boolean(element.required),
            })) : [],
            otherHeadings: all(document, 'h1, h2, h3, h4, h5, h6')
                .filter(element => element !== title && visible(element))
                .map(element => [element.localName, text(element), element.id]),
        },
        current: {
            count: all(document, '[aria-current="page"]').length,
            ownerCurrent: owner?.getAttribute('aria-current') ?? null,
            linkCurrent: currentLink?.getAttribute('aria-current') ?? null,
            link: currentLink ? describeInteractive(currentLink) : null,
            siblings: neighbors.filter(element => element !== currentLink).map(element => ({
                ...describeInteractive(element), current: element.getAttribute('aria-current'),
                parentCurrent: element.parentElement.getAttribute('aria-current'),
            })),
        },
        disabled: {
            tab: disabledTab ? describeInteractive(disabledTab) : null,
            neighbors: peerTabs
                .filter(element => element !== disabledTab).map(describeInteractive),
        },
    };
}"""



# A whole-page audit for "Check my page": the common failures WebAIM finds on most homepages.
# Each item keeps its index among all elements of its kind, so before and after compare stably.
AUDIT = """() => {
    const text = element => element.textContent.replace(/\\s+/g, ' ').trim();
    const visible = element => element.getClientRects().length > 0 &&
        getComputedStyle(element).visibility === 'visible';
    const snippet = element => {
        const tag = element.outerHTML;
        const end = tag.indexOf('>');
        return (end === -1 ? tag : tag.slice(0, end + 1)).slice(0, 160);
    };
    const named = element => ['aria-label', 'aria-labelledby', 'title']
        .some(name => (element.getAttribute(name) || '').trim());
    const fields = [...document.querySelectorAll('input, select, textarea')]
        .map((element, index) => ({element, index}))
        .filter(({element}) => !['hidden', 'submit', 'reset', 'button', 'image']
            .includes((element.getAttribute('type') || 'text').toLowerCase()) && visible(element))
        .map(({element, index}) => ({
            index, tag: element.localName, type: element.type, id: element.id,
            name: element.getAttribute('name'), placeholder: element.getAttribute('placeholder'),
            label: [...(element.labels || [])].map(text).join(' ').trim(), named: named(element),
            snippet: snippet(element),
        }));
    const images = [...document.querySelectorAll('img')]
        .map((element, index) => ({element, index}))
        .filter(({element}) => !element.hasAttribute('alt') && !named(element)
            && element.getAttribute('role') !== 'presentation' && element.getAttribute('aria-hidden') !== 'true')
        .map(({element, index}) => ({index, snippet: snippet(element)}));
    const links = [...document.querySelectorAll('a[href]')]
        .map((element, index) => ({element, index}))
        .filter(({element}) => visible(element) && !text(element) && !named(element)
            && ![...element.querySelectorAll('img[alt]')].some(image => image.alt.trim())
            && ![...element.querySelectorAll('[aria-label], [title]')].some(named)
            && ![...element.querySelectorAll('svg title')].some(title => title.textContent.trim()))
        .map(({element, index}) => ({index, snippet: snippet(element)}));
    const parse = value => {
        const match = value.match(/rgba?\\(([^)]+)\\)/);
        if (!match) return null;
        const parts = match[1].split(/[\\s,\\/]+/).filter(Boolean).map(Number);
        return {r: parts[0], g: parts[1], b: parts[2], a: parts.length > 3 ? parts[3] : 1};
    };
    const luminance = ({r, g, b}) => {
        const channel = value => {
            value /= 255;
            return value <= 0.03928 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4;
        };
        return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b);
    };
    const backdrop = element => {
        for (let node = element; node; node = node.parentElement) {
            const style = getComputedStyle(node);
            if (style.backgroundImage !== 'none') return null;
            const color = parse(style.backgroundColor);
            if (color && color.a >= 1) return color;
            if (color && color.a > 0) return null;
        }
        return {r: 255, g: 255, b: 255, a: 1};
    };
    // What is actually painted under the text: the first solid background among the elements
    // stacked at the text's centre, skipping the text's own element and its children. This
    // catches backgrounds drawn by a positioned layer that is not an ancestor of the text.
    const paintedBackdrop = element => {
        element.scrollIntoView({block: 'center', inline: 'center'});
        const box = element.getBoundingClientRect();
        const stack = document.elementsFromPoint(box.left + box.width / 2, box.top + box.height / 2);
        for (const node of stack) {
            if (node === element || element.contains(node)) continue;
            const style = getComputedStyle(node);
            if (style.backgroundImage !== 'none') return null;
            const color = parse(style.backgroundColor);
            if (color && color.a >= 1) return color;
            if (color && color.a > 0) return null;
        }
        return stack.length ? {r: 255, g: 255, b: 255, a: 1} : null;
    };
    const ratioOf = (foreground, background) => {
        const [light, dark] = [luminance(foreground), luminance(background)].sort((a, b) => b - a);
        return (light + 0.05) / (dark + 0.05);
    };
    const contrast = [];
    const all = document.body ? [...document.body.querySelectorAll('*')] : [];
    for (const [index, element] of all.entries()) {
        if (contrast.length >= 12 || ['script', 'style', 'svg'].includes(element.localName) || !visible(element)) continue;
        const own = [...element.childNodes].filter(node => node.nodeType === 3)
            .map(node => node.textContent).join('').replace(/\\s+/g, ' ').trim();
        if (!own) continue;
        const style = getComputedStyle(element);
        const box = element.getBoundingClientRect();
        // Text kept only for screen readers (pushed off screen, clipped or shrunk) has no color to judge.
        if (Math.abs(parseFloat(style.textIndent)) >= 999 || parseFloat(style.fontSize) < 2 || box.width <= 1 || box.height <= 1
            || /inset\(50%|inset\(100%/.test(style.clipPath) || /rect\(0(px)?,? 0(px)?,? 0(px)?,? 0(px)?\)/.test(style.clip)) continue;
        const foreground = parse(style.color);
        const background = backdrop(element);
        if (!foreground || !background || foreground.a < 1) continue;
        const size = parseFloat(style.fontSize);
        const large = size >= 24 || (Number(style.fontWeight) >= 700 && size >= 18.66);
        const needed = large ? 3 : 4.5;
        let ratio = ratioOf(foreground, background);
        if (ratio < needed) {
            // Confirm against what is really painted behind the text before reporting it.
            const painted = paintedBackdrop(element);
            if (!painted) continue;
            ratio = ratioOf(foreground, painted);
        }
        if (ratio < needed) contrast.push({index, text: own.slice(0, 80), ratio: Math.floor(ratio * 100) / 100,
                                           needed, snippet: snippet(element)});
    }
    window.scrollTo(0, 0);
    return {fields, images: images.slice(0, 20), links: links.slice(0, 20), contrast,
            lang: (document.documentElement.getAttribute('lang') || '').trim()};
}"""


def inspect(source):
    """Inspect one source revision in a new Chromium process and offline context."""
    try:
        from playwright.sync_api import Error, sync_playwright
    except ImportError as exc:
        raise BrowserUnavailable("Install Playwright and Chromium to run the browser checks.") from exc

    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(timeout=8000)
            try:
                context = browser.new_context(
                    java_script_enabled=False, offline=True, service_workers="block"
                )

                def route_fixture(route):
                    request = route.request
                    if request.url == _FIXTURE_URL and request.resource_type == "document":
                        route.fulfill(status=200, headers=_HEADERS, body=source)
                    else:
                        route.abort()

                context.route("**/*", route_fixture)
                page = context.new_page()
                page.set_default_timeout(4000)
                page.goto(_FIXTURE_URL, wait_until="domcontentloaded")
                return _read_semantics(page)
            finally:
                browser.close()
    except (Error, OSError) as exc:
        raise BrowserUnavailable("Chromium could not complete the isolated browser checks.") from exc


def _read_semantics(page):
    result = page.evaluate(_DOM_INSPECTION, {
        "currentLinkSelector": _CURRENT_LINK,
        "disabledTabSelector": _DISABLED_TAB,
    })
    result["heading"]["levelOne"] = page.get_by_role("heading", level=1).count()
    result["heading"]["mainLevelOne"] = page.locator("main h1").and_(
        page.get_by_role("heading", level=1)
    ).count()
    result["heading"]["mainLevelTwo"] = page.locator("main h2").and_(
        page.get_by_role("heading", level=2)
    ).count()
    main_heading = page.locator("main h1, main h2").and_(page.get_by_role("heading"))
    title = result["heading"]["title"]
    result["heading"]["namedTitle"] = bool(title and main_heading.and_(page.get_by_role(
        "heading", name=title["text"], exact=True
    )).count() == 1)
    if title is not None and main_heading.count() == 1:
        result["heading"]["accessibilitySnapshot"] = main_heading.aria_snapshot()
    enabled_links = page.get_by_role("link", disabled=False)
    current_link = page.locator(_CURRENT_LINK).and_(enabled_links)
    result["current"]["isLink"] = result["current"]["link"] is not None and current_link.count() == 1
    if result["current"]["isLink"]:
        result["current"]["accessibilitySnapshot"] = current_link.aria_snapshot()
    target = page.locator(_DISABLED_TAB)
    tab = target.and_(page.get_by_role("tab"))
    result["disabled"]["isTab"] = result["disabled"]["tab"] is not None and tab.count() == 1
    if result["disabled"]["isTab"]:
        result["disabled"]["accessibilitySnapshot"] = tab.aria_snapshot()
    result["disabled"]["isDisabled"] = target.and_(page.get_by_role("tab", disabled=True)).count() == 1
    result["disabled"]["enabledTabs"] = 0
    if result["disabled"]["isTab"]:
        group = tab.locator('xpath=ancestor::*[@role="tablist"][1]')
        if group.count() == 1:
            enabled = group.get_by_role("tab", disabled=False)
            result["disabled"]["enabledTabs"] = enabled.evaluate_all(
                """tabs => tabs.filter(tab => tab.closest('[role="tablist"]') ===
                document.querySelector('a.nav-link.disabled[role="tab"]').closest('[role="tablist"]')).length"""
            )
    result["name"] = {
        "buttons": page.get_by_role("button").count(),
        "unnamed": page.get_by_role("button", name="", exact=True).count(),
    }
    result["outline"] = _screen_reader_outline(page, result["current"])
    result["audit"] = page.evaluate(AUDIT)
    return result


_OUTLINE_LINES = 80
_OUTLINE_LINE_CHARS = 160


def _screen_reader_outline(page, current):
    """Chromium's accessibility snapshot of the page, as assistive technology reads it.

    Playwright's snapshot omits aria-current, so the current-page state of the
    inspected pagination link is added from the DOM observation above.
    """
    try:
        lines = page.locator("body").aria_snapshot().splitlines()
    except Exception:  # The outline is explanatory; its absence never changes a decision.
        return None
    link = current.get("link")
    if current.get("isLink") and link and current.get("linkCurrent"):
        target = f'- link "{link["text"]}"'
        for index, line in enumerate(lines):
            if line.strip().rstrip(":") == target:
                suffix = ":" if line.endswith(":") else ""
                lines[index] = f'{line.rstrip(":")} [current={current["linkCurrent"]}]{suffix}'
                break
    lines = [line for line in lines if not line.strip().startswith("- /")]
    clipped = [line[:_OUTLINE_LINE_CHARS] for line in lines[:_OUTLINE_LINES]]
    if len(lines) > _OUTLINE_LINES:
        clipped.append(f"… {len(lines) - _OUTLINE_LINES} more lines")
    return "\n".join(clipped)
