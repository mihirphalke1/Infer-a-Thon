"""Read browser semantics with JavaScript disabled in the inspected document."""

import os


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
# Each item keeps its index among all elements of its tag, plus its raw attributes, so a source
# edit can be refused unless the source element is certainly the one the browser reported.
AUDIT = r"""(unnamedButtons) => {
    const LIMIT = 500;
    const squash = value => (value || '').replace(/\s+/g, ' ').trim();
    const text = element => squash(element.textContent);
    const visible = element => element.getClientRects().length > 0 &&
        getComputedStyle(element).visibility === 'visible';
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
    const identify = element => ({
        tag: element.localName, tagIndex: order.get(element),
        attrs: Object.fromEntries(['id', 'class', 'name', 'type', 'href', 'src']
            .filter(name => element.hasAttribute(name)).map(name => [name, element.getAttribute(name)])),
    });
    const named = element => ['aria-label', 'title'].some(name => squash(element.getAttribute(name)))
        || (element.getAttribute('aria-labelledby') || '').split(/\s+/).filter(Boolean)
            .some(id => { const target = document.getElementById(id);
                          return target && (text(target) || squash(target.getAttribute('aria-label')) || squash(target.alt)); });
    const exposed = element => !element.closest('[aria-hidden="true"]');
    // "Presentation" is ignored by browsers on anything a person can focus.
    const focusable = element => element.tabIndex >= 0 && !element.disabled;
    const decorative = element => ['presentation', 'none'].includes(element.getAttribute('role')) && !focusable(element);
    const shown = element => element.checkVisibility({visibilityProperty: true});

    // Visible words written just before a field: the previous element, or the previous cell of a table.
    const nearby = element => {
        for (let node = element, level = 0; node && level < 2; node = node.parentElement, level += 1) {
            for (const side of [node.previousSibling, node.previousElementSibling]) {
                if (!side || (side.nodeType === 1 && (side.matches('input, select, textarea, button, script, style, form')
                    || side.querySelector('input, select, textarea, button') || !visible(side)))) continue;
                const words = squash(side.textContent);
                if (words) return words.length <= 60 ? words : '';
            }
            if (['TD', 'FORM', 'BODY'].includes(node.parentElement?.tagName) && node.parentElement.tagName !== 'TD') break;
        }
        return '';
    };
    const fields = [...document.querySelectorAll('input, select, textarea')]
        .map((element, index) => ({element, index}))
        .filter(({element}) => !['hidden', 'submit', 'reset', 'button', 'image']
            .includes((element.getAttribute('type') || 'text').toLowerCase()) && visible(element) && exposed(element)
            && !decorative(element))
        .map(({element, index}) => ({
            index, ...identify(element), type: element.type, id: element.id,
            name: element.getAttribute('name'), placeholder: element.getAttribute('placeholder'),
            label: squash([...(element.labels || [])].map(text).join(' ')), named: named(element),
            nearby: nearby(element), snippet: snippet(element),
        }));

    const customFields = [...document.querySelectorAll('[role="textbox"], [role="searchbox"], [role="combobox"], '
        + '[role="listbox"], [role="spinbutton"], [role="slider"], [role="checkbox"], [role="radio"], [role="switch"]')]
        .filter(element => !element.matches('input, select, textarea, button') && shown(element) && exposed(element) && !named(element)
            && !(['checkbox', 'radio', 'switch'].includes(element.getAttribute('role')) && text(element)))
        .map(element => ({...identify(element), type: element.getAttribute('role'), id: element.id, nearby: nearby(element),
                          snippet: snippet(element)}));

    const around = element => {
        const figure = element.closest('figure');
        const control = element.closest('a[href], button');
        return {caption: figure ? squash(figure.querySelector('figcaption')?.textContent).slice(0, 150) : '',
                controlText: control ? text(control).slice(0, 80) : ''};
    };
    const images = [...document.querySelectorAll('img')]
        .map((element, index) => ({element, index}))
        .filter(({element}) => (element.alt === '' ? !element.hasAttribute('alt') || focusable(element) : !squash(element.alt))
            && !named(element) && exposed(element) && !decorative(element) && shown(element))
        .map(({element, index}) => ({index, ...identify(element), ...around(element), snippet: snippet(element)}));

    // Words the page already attaches to an icon-only control: icon classes, sprite names, tooltips.
    const hints = element => {
        const found = [];
        for (const node of [element, ...element.querySelectorAll('*')].slice(0, 12)) {
            for (const name of ['data-content', 'data-tooltip', 'data-original-title', 'data-title', 'data-label']) {
                if (squash(node.getAttribute(name))) found.push(['tooltip', squash(node.getAttribute(name)).slice(0, 80)]);
            }
            if (node.localName === 'use') found.push(['icon', node.getAttribute('href') || node.getAttribute('xlink:href') || '']);
            if (node.localName === 'img') found.push(['image', node.getAttribute('src') || '']);
            if (node.getAttribute('class')) found.push(['class', node.getAttribute('class').slice(0, 160)]);
        }
        return found;
    };
    const drawings = [...document.querySelectorAll('[role="img"]:not(img)')]
        .filter(element => shown(element) && exposed(element) && !named(element)
            && ![...element.querySelectorAll('title')].some(title => squash(title.textContent)))
        .map(element => ({...identify(element), ...around(element), hints: hints(element), snippet: snippet(element)}));
    const links = [...document.querySelectorAll('a[href]')]
        .map((element, index) => ({element, index}))
        .filter(({element}) => visible(element) && exposed(element) && !text(element) && !named(element)
            && ![...element.querySelectorAll('img[alt]')].some(image => squash(image.alt) && !decorative(image))
            && ![...element.querySelectorAll('[aria-label], [title], [aria-labelledby]')].some(named)
            && ![...element.querySelectorAll('svg title')].some(title => squash(title.textContent)))
        .map(({element, index}) => ({index, ...identify(element), hints: hints(element), snippet: snippet(element)}));
    const areas = [...document.querySelectorAll('map area[href]')]
        .filter(element => !squash(element.alt) && !named(element) && exposed(element)
            && [...document.querySelectorAll('img[usemap]')].some(image => shown(image)
                && image.getAttribute('usemap') === `#${element.closest('map').name}`))
        .map(element => ({...identify(element), hints: [], snippet: snippet(element)}));
    const buttons = unnamedButtons.map((element, index) => ({
        index, ...identify(element), hints: hints(element), snippet: snippet(element)}));

    // Let the browser itself turn any CSS color (hex, oklch, color-mix...) into red, green, blue and alpha.
    const canvas = document.createElement('canvas');
    canvas.width = canvas.height = 1;
    const brush = canvas.getContext('2d', {willReadFrequently: true});
    const colors = new Map();
    const parse = value => {
        if (!colors.has(value)) {
            const match = value.match(/^rgba?\(([\d.]+), ([\d.]+), ([\d.]+)(?:, ([\d.]+))?\)$/);
            if (match) colors.set(value, {r: +match[1], g: +match[2], b: +match[3], a: match[4] === undefined ? 1 : +match[4]});
            else {
                brush.clearRect(0, 0, 1, 1);
                brush.fillStyle = value;
                brush.fillRect(0, 0, 1, 1);
                const [r, g, b, a] = brush.getImageData(0, 0, 1, 1).data;
                colors.set(value, {r, g, b, a: a / 255});
            }
        }
        return colors.get(value);
    };
    const over = (top, bottom) => ({
        r: top.r * top.a + bottom.r * (1 - top.a), g: top.g * top.a + bottom.g * (1 - top.a),
        b: top.b * top.a + bottom.b * (1 - top.a), a: 1});
    const luminance = ({r, g, b}) => {
        const channel = value => {
            value /= 255;
            return value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4;
        };
        return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b);
    };
    const ratioOf = (foreground, background) => {
        const [light, dark] = [luminance(foreground), luminance(background)].sort((a, b) => b - a);
        return (light + 0.05) / (dark + 0.05);
    };
    // Blend the backgrounds of these elements, front to back, over white. Null when an image or
    // gradient is in the way, because then no single color is behind the text.
    const blend = nodes => {
        const layers = [];
        for (const node of nodes) {
            const style = getComputedStyle(node);
            if (style.backgroundImage !== 'none' || ['img', 'video', 'canvas', 'picture'].includes(node.localName)) return null;
            const color = parse(style.backgroundColor);
            if (color.a > 0) layers.push(color);
            if (color.a >= 1) break;
        }
        return layers.reduceRight((below, layer) => over(layer, below), {r: 255, g: 255, b: 255, a: 1});
    };
    const lineage = element => {
        const nodes = [];
        for (let node = element; node; node = node.parentElement) nodes.push(node);
        return nodes;
    };
    // What is really painted under the text: the element itself and everything stacked below it at
    // the text's centre. This catches a background drawn by a positioned layer that is not an ancestor.
    const painted = (element, range) => {
        element.scrollIntoView({block: 'center', inline: 'center'});
        const box = [...range.getClientRects()].find(rect => rect.width > 1 && rect.height > 1);
        if (!box) return undefined;
        const stack = document.elementsFromPoint(box.left + box.width / 2, box.top + box.height / 2);
        const position = stack.indexOf(element);
        return position === -1 ? undefined : blend(stack.slice(position));
    };
    const inactiveNames = new Set([...document.querySelectorAll('[aria-labelledby]:is([disabled], [aria-disabled="true"])')]
        .flatMap(element => element.getAttribute('aria-labelledby').split(/\s+/)));
    const inactive = element => element.closest('[disabled], [aria-disabled="true"], [inert], [aria-hidden="true"]')
        || element.closest('label')?.control?.disabled || inactiveNames.has(element.closest('[id]')?.id);
    // See-through text is blended with what is behind it. That is only exact when the see-through
    // part has no background of its own.
    const seeThrough = chain => {
        let amount = 1, clear = true;
        for (const node of chain) {
            const style = getComputedStyle(node);
            clear = clear && style.backgroundImage === 'none' && parse(style.backgroundColor).a === 0;
            const opacity = parseFloat(style.opacity);
            if (opacity < 1 && !clear) return null;
            amount *= opacity;
        }
        return amount;
    };
    const contrast = [];
    let contrastUnsure = 0, contrastCapped = false;
    const reveal = document.createElement('style');
    reveal.textContent = '* { pointer-events: auto !important; scroll-behavior: auto !important; }';
    const all = document.body ? [document.body, ...document.body.querySelectorAll('*')] : [];
    document.documentElement.append(reveal);
    for (const [index, element] of all.entries()) {
        if (['script', 'style', 'noscript', 'title', 'option', 'optgroup'].includes(element.localName)
            || element.namespaceURI !== 'http://www.w3.org/1999/xhtml' || !visible(element)) continue;
        const nodes = [...element.childNodes].filter(node => node.nodeType === 3 && squash(node.textContent));
        const own = squash(nodes.map(node => node.textContent).join(' '));
        if (!own || !/[\p{L}\p{N}]/u.test(own) || inactive(element)) continue;
        const style = getComputedStyle(element);
        const box = element.getBoundingClientRect();
        // Text kept only for screen readers (pushed off screen, clipped or shrunk) has no color to judge.
        if (Math.abs(parseFloat(style.textIndent)) >= 999 || parseFloat(style.fontSize) < 2 || box.width <= 1 || box.height <= 1
            || box.right + scrollX <= 0 || box.bottom + scrollY <= 0
            || /inset\((50|100)%/.test(style.clipPath) || /rect\(0(px)?,? 0(px)?,? 0(px)?,? 0(px)?\)/.test(style.clip)) continue;
        const chain = lineage(element);
        const opacity = seeThrough(chain);
        const ink = {...parse(style.color)};
        ink.a *= opacity ?? 1;
        if (ink.a === 0 || chain.some(node => parseFloat(getComputedStyle(node).opacity) === 0)) continue;
        const size = parseFloat(style.fontSize);
        const needed = size >= 24 || (Number(style.fontWeight) >= 700 && size >= 18.66) ? 3 : 4.5;
        const judge = background => {
            const drawn = ink.a < 1 ? over(ink, background) : ink;
            return {drawn, background, ratio: ratioOf(drawn, background)};
        };
        const inherited = blend(chain);
        if (inherited && opacity !== null && judge(inherited).ratio >= needed) continue;
        // Confirm against what is really painted behind the text before reporting it.
        const range = document.createRange();
        range.selectNodeContents(nodes[0]);
        const behind = painted(element, range);
        if (behind === undefined) continue;
        if (behind === null || opacity === null || style.textShadow !== 'none') { contrastUnsure += 1; continue; }
        const result = judge(behind);
        if (result.ratio >= needed) continue;
        if (contrast.length >= LIMIT) { contrastCapped = true; break; }
        const list = color => [color.r, color.g, color.b].map(Math.round);
        contrast.push({index, ...identify(element), text: own.slice(0, 80), ratio: Math.floor(result.ratio * 100) / 100,
                       needed, color: list(result.drawn), background: list(result.background), opacity: Math.round((opacity ?? 1) * 100) / 100,
                       ownBackground: parse(style.backgroundColor).a === 1,
                       important: element.style.getPropertyPriority('color') === 'important', snippet: snippet(element)});
    }
    reveal.remove();
    window.scrollTo(0, 0);

    const headings = [...document.querySelectorAll('h1, h2, h3, h4, h5, h6, [role="heading"]')]
        .filter(element => visible(element) && text(element)).slice(0, 50)
        .map(element => ({...identify(element), text: text(element).slice(0, 120), size: parseFloat(getComputedStyle(element).fontSize)}));
    const meta = name => squash(document.querySelector(`meta[property="${name}"], meta[name="${name}"]`)?.content);
    return {fields, customFields, images: images.slice(0, LIMIT), drawings, links: links.slice(0, LIMIT), areas, buttons, contrast,
            contrastUnsure, contrastCapped, counts, headings,
            lang: squash(document.documentElement.getAttribute('lang')),
            title: squash(document.title), siteName: meta('og:site_name').slice(0, 80),
            locale: meta('og:locale').slice(0, 20), sampleText: squash(document.body?.innerText).slice(0, 3000)};
}"""


# The browser never needs the server's secrets, such as the SIE key.
_BROWSER_ENV = ("PATH", "HOME", "TMPDIR", "LANG", "PLAYWRIGHT_BROWSERS_PATH", "FONTCONFIG_PATH", "SYSTEMROOT")


def launch(playwright, **options):
    """Start Chromium with its own process sandbox on and without the server's environment.

    LANDMARK_CHROMIUM_SANDBOX=0 is only for containers, where the container is the boundary.
    """
    return playwright.chromium.launch(
        timeout=15000, chromium_sandbox=os.environ.get("LANDMARK_CHROMIUM_SANDBOX") != "0",
        env={name: os.environ[name] for name in _BROWSER_ENV if name in os.environ}, **options)


def inspect(source):
    """Inspect one source revision in a new Chromium process and offline context."""
    try:
        from playwright.sync_api import Error, sync_playwright
    except ImportError as exc:
        raise BrowserUnavailable("Install Playwright and Chromium to run the browser checks.") from exc

    try:
        with sync_playwright() as playwright:
            browser = launch(playwright)
            try:
                return inspect_in(browser, source)
            finally:
                browser.close()
    except (Error, OSError) as exc:
        raise BrowserUnavailable("Chromium could not complete the isolated browser checks.") from exc


def inspect_in(browser, source):
    """Inspect a page in a fresh offline context of a running browser."""
    context = browser.new_context(java_script_enabled=False, offline=True, service_workers="block")
    try:
        page = open_fixture(context, source, _HEADERS)
        return _read_semantics(page)
    finally:
        context.close()


def open_fixture(context, source, headers):
    def route_fixture(route):
        request = route.request
        if request.url == _FIXTURE_URL and request.resource_type == "document":
            route.fulfill(status=200, headers=headers, body=source)
        else:
            route.abort()

    context.route("**/*", route_fixture)
    page = context.new_page()
    page.set_default_timeout(10000)
    page.goto(_FIXTURE_URL, wait_until="domcontentloaded")
    return page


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
    unnamed = page.get_by_role("button", name="", exact=True).element_handles()
    result["name"] = {"buttons": page.get_by_role("button").count(), "unnamed": len(unnamed)}
    result["levelOne"] = result["heading"]["levelOne"]
    result["outline"] = _screen_reader_outline(page, result["current"])
    result["audit"] = page.evaluate(AUDIT, unnamed)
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
