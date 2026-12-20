"""Use the page the way people do, and report where it lets them down.

Reading the code finds missing names. These checks press keys, zoom in, change text
spacing, ask for less motion, measure what a finger has to hit and send an empty form,
then look at what happened in the browser. They are plain browser tests: no model
decides anything here.

Every check works on a static copy (scripts off). On a live page (website checks run
in the sandbox, see sandbox.py) the keyboard and form tests also see what the page's
scripts do, such as a focus trap or an error message that appears.
"""

from base64 import b64encode
from hashlib import sha256
from time import monotonic

from .rules import RULES

STEPS = 80          # Tab presses in the keyboard walk
LOOKS = 40          # focus indicators compared with screenshots
NARROW = 320        # CSS pixels: what 1280 pixels look like at 400% zoom

_HELPERS = r"""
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
    const identify = element => ({tag: element.localName, tagIndex: order.get(element), snippet: snippet(element),
                                  name: squash(element.getAttribute('aria-label')) || text(element).slice(0, 60)});
    const shown = element => element.checkVisibility({visibilityProperty: true, opacityProperty: true});
"""

# Where focus is now, and whether something fixed or sticky covers it completely.
_FOCUS = r"""() => {
""" + _HELPERS + r"""
    const element = document.activeElement;
    if (!element || element === document.body || element === document.documentElement) return null;
    const box = element.getBoundingClientRect();
    const points = [[box.left + box.width / 2, box.top + box.height / 2], [box.left + 2, box.top + 2],
                    [box.right - 2, box.top + 2], [box.left + 2, box.bottom - 2], [box.right - 2, box.bottom - 2]];
    const inView = box.bottom > 0 && box.right > 0 && box.top < innerHeight && box.left < innerWidth;
    const coverOf = ([x, y]) => {
        if (x < 0 || y < 0 || x >= innerWidth || y >= innerHeight) return null;
        const top = document.elementFromPoint(x, y);
        if (!top || top === element || element.contains(top) || top.contains(element)) return null;
        for (let node = top; node && node !== document.body; node = node.parentElement) {
            if (['fixed', 'sticky'].includes(getComputedStyle(node).position)) return node;
        }
        return null;
    };
    // A cookie notice, a dialog or a message area is closed or dismissed on the real page, often by the scripts a
    // copy doesn't run, and an empty fixed box hides nothing anyone sees. Only a real bar counts.
    const passing = node => {
        for (let at = node; at && at !== document.body; at = at.parentElement) {
            const role = at.getAttribute('role') || '';
            if (/^(dialog|alertdialog|status|alert|log)$/.test(role) || at.hasAttribute('aria-live') || at.localName === 'dialog'
                || /cookie|consent|gdpr|privacy|onetrust|didomi|cmp-|notif|toast|snackbar|chat|intercom|drift|zendesk/i
                    .test(`${at.id} ${at.getAttribute('class') || ''}`)) return true;
        }
        return !(node.innerText || '').trim() && !node.querySelector('img, svg, video, canvas');
    };
    const covers = inView && box.width > 0 ? points.map(coverOf) : [];
    // A layer over most of the screen is a pop-up or a sign-in sheet, not a sticky bar that hides focus.
    const layer = node => { const area = node.getBoundingClientRect(); return area.width * area.height > innerWidth * innerHeight / 2; };
    const cover = covers.length && covers.every(Boolean) && !passing(covers[0]) && !layer(covers[0]) ? covers[0] : null;
    const dialog = element.closest('dialog[open], [role="dialog"], [role="alertdialog"], [aria-modal="true"]');
    return {...identify(element), box: [box.left, box.top, box.width, box.height], inView,
            covered: cover ? snippet(cover) : null, inDialog: Boolean(dialog), tabIndex: element.tabIndex};
}"""

# Some sites draw the focus ring with their own scripts, which add a class such as "focus-visible" while
# someone uses the keyboard. In a copy with the scripts removed that class never appears, so an
# unchanged look on focus proves nothing there.
_SCRIPTED_FOCUS = r"""() => {
    if (document.querySelector('script:not([type="application/ld+json"]):not([type="application/json"])')) return false;
    for (const sheet of document.styleSheets) {
        let rules;
        try { rules = sheet.cssRules; } catch { continue; }
        for (const rule of rules || []) {
            if (/\.[\w-]*(focus-?visible|focusvisible|keyboard-?focus|is-focused|focus-ring)[\w-]*/i.test(rule.selectorText || '')) return true;
        }
    }
    return false;
}"""

_FACTS = r"""() => {
""" + _HELPERS + r"""
    const focusable = element => element.tabIndex >= 0 && !element.disabled && shown(element);
    const interactive = 'a[href], button, input:not([type="hidden"]), select, textarea, summary, [role="button"], [role="link"], '
        + '[role="checkbox"], [role="radio"], [role="switch"], [role="tab"], [role="menuitem"], [role="option"], [tabindex]:not([tabindex="-1"])';
    const targets = [...document.querySelectorAll(interactive)].filter(element => shown(element) && !element.closest('[inert], [aria-hidden="true"]'));
    const boxes = new Map(targets.map(element => [element, element.getBoundingClientRect()]));

    // Positive tabindex makes focus jump around the page in an order nobody sees.
    const jumps = [...document.querySelectorAll('[tabindex]')].filter(element => element.tabIndex > 0 && shown(element))
        .slice(0, 50).map(identify);

    // It looks and acts like a control, but a keyboard can't reach it.
    // Tabs, menus and lists often keep one item in the Tab order and move between the rest with the arrow
    // keys ("roving tabindex"). The items may sit in their own <li>, so look across the whole group.
    const roving = element => {
        const group = element.closest('[role="tablist"], [role="menu"], [role="menubar"], [role="listbox"], [role="radiogroup"], '
            + '[role="tree"], [role="grid"], [role="toolbar"]') || element.parentElement?.parentElement || element.parentElement;
        return [...(group?.querySelectorAll(`[role="${element.getAttribute('role')}"]`) || [])]
            .some(other => other !== element && other.tabIndex >= 0);
    };
    const managed = element => {
        const item = element.closest('li') || element;
        const group = [...(item.parentElement?.children || [])].filter(other => other !== item);
        return group.length > 0 && group.every(other => other.querySelector('[tabindex="-1"]') || other.getAttribute('tabindex') === '-1');
    };
    const unreachable = [];
    for (const element of document.querySelectorAll('[role="button"], [role="link"], [role="checkbox"], [role="switch"], '
        + '[role="tab"], [role="menuitem"], [role="option"], [onclick], a:not([href])')) {
        if (unreachable.length >= 60 || !shown(element) || element.tabIndex >= 0 || element.closest('[aria-activedescendant], [inert], [aria-hidden="true"]')) continue;
        if (element.localName === 'a' && !element.hasAttribute('onclick') && !element.getAttribute('role')) continue;
        // onclick="" does nothing. Sites put it on page-wide containers so that taps register on old iPhones.
        if (!element.getAttribute('role') && element.hasAttribute('onclick') && !squash(element.getAttribute('onclick'))) continue;
        if (element.querySelector('a[href], button, input, select, textarea, [tabindex="0"]')) continue;
        if (['tab', 'menuitem', 'option', 'radio'].includes(element.getAttribute('role')) && roving(element)) continue;
        // A list of controls that all say tabindex="-1" is a menu whose script moves focus with the arrow keys.
        if (element.getAttribute('tabindex') === '-1' && managed(element)) continue;
        if (element.getAttribute('aria-disabled') === 'true') continue;
        // A repeat of a link the keyboard already reaches, such as a product's price beside its name,
        // is kept out of the Tab order on purpose so keyboard users don't meet it twice.
        const address = element.closest('a[href]')?.href;
        if (address && [...document.querySelectorAll('a[href]')].some(other => other.href === address && focusable(other))) continue;
        unreachable.push({...identify(element), why: element.getAttribute('role') ? `role="${element.getAttribute('role')}"` : 'a click handler'});
    }
    // A pointer cursor with nothing focusable in or around it: almost always a div that only a mouse can use.
    const pointers = [];
    // A card often has a see-through link laid over it, so the click lands on the link, which a keyboard reaches.
    const overlaid = (element, box) => {
        let node = element.parentElement;
        for (let level = 0; node && node !== document.body && level < 6; level += 1, node = node.parentElement) {
            const links = node.querySelectorAll('a[href], button, [role="button"], [role="link"]');
            if (links.length > 60) return false;
            for (const link of links) {
                const cover = link.getBoundingClientRect();
                if (cover.left <= box.left + 2 && cover.top <= box.top + 2 && cover.right >= box.right - 2 && cover.bottom >= box.bottom - 2) return true;
            }
        }
        return false;
    };
    for (const element of document.body ? document.body.querySelectorAll('div, span, li, img, svg, i, p, td') : []) {
        if (pointers.length >= 40) break;
        if (getComputedStyle(element).cursor !== 'pointer' || !shown(element)) continue;
        if (element.parentElement && getComputedStyle(element.parentElement).cursor === 'pointer') continue;
        if (element.closest('a[href], button, label, summary, [tabindex], select, input, [role="button"], [role="link"], [contenteditable="true"]')) continue;
        if (element.querySelector('a[href], button, input, select, textarea, label, [tabindex]')) continue;
        const box = element.getBoundingClientRect();
        if (box.width < 8 || box.height < 8) continue;
        if (overlaid(element, box)) continue;
        // Words beside a menu button ("About" next to its ▾ button) open the same menu, which the keyboard reaches.
        if ([...(element.parentElement?.children || [])].some(other => other !== element
            && other.matches('button, [role="button"], a[href]') && other.matches('[aria-expanded], [aria-haspopup], [aria-controls]'))) continue;
        pointers.push({...identify(element), why: 'a pointer cursor'});
    }

    // Targets smaller than 24 by 24 pixels, unless they have room around them (WCAG 2.5.8).
    const centre = box => [box.left + box.width / 2, box.top + box.height / 2];
    const distanceTo = ([x, y], box) => Math.hypot(Math.max(box.left - x, 0, x - box.right), Math.max(box.top - y, 0, y - box.bottom));
    const small = box => box.width < 23.5 || box.height < 23.5;
    // WCAG's other exception: a size set by the browser and not changed by the author. An unstyled twin
    // of the control, put in the same place, shows the browser's size; if every short side matches it,
    // the author didn't make the control small.
    const browserSized = (element, box) => {
        if (!element.matches('button, input, select, textarea, summary')) return false;
        const twin = document.createElement(element.localName);
        if (element.getAttribute('type')) twin.setAttribute('type', element.getAttribute('type'));
        if (element.localName === 'input' && element.value) twin.setAttribute('value', element.value);
        twin.textContent = element.localName === 'input' ? '' : element.textContent;
        element.after(twin);
        const plain = twin.getBoundingClientRect();
        twin.remove();
        return (box.width >= 23.5 || Math.abs(box.width - plain.width) <= 1)
            && (box.height >= 23.5 || Math.abs(box.height - plain.height) <= 1);
    };
    const tiny = [];
    for (const element of targets) {
        if (tiny.length >= 120) break;
        const box = boxes.get(element);
        // Smaller than 4 pixels is hidden text for screen readers, not something anyone taps. And a target
        // short in only one direction, like a line of footer links, is left out: Landmark reports the clear
        // cases, buttons and icons small both ways, and raises fewer alarms than WCAG's exact rule would.
        if (!box.width || !box.height || box.width < 4 || box.height < 4) continue;
        if (box.width >= 23.5 || box.height >= 23.5) continue;
        const style = getComputedStyle(element);
        // Exceptions: a link inside a sentence, and the browser's own unstyled checkboxes and radio buttons.
        if (element.localName === 'a' && style.display === 'inline'
            && squash(element.parentElement?.textContent).length > text(element).length + 20) continue;
        if (element.matches('input[type="checkbox"], input[type="radio"]') && style.appearance !== 'none') continue;
        if (element.closest('label')) continue;
        if (browserSized(element, box)) continue;
        const point = centre(box);
        const crowded = targets.some(other => {
            if (other === element || other.contains(element) || element.contains(other)) return false;
            const theirs = boxes.get(other);
            if (!theirs.width || !theirs.height) return false;
            return distanceTo(point, theirs) < 12 || (small(theirs) && Math.hypot(point[0] - centre(theirs)[0], point[1] - centre(theirs)[1]) < 24);
        });
        if (crowded) tiny.push({...identify(element), size: [Math.round(box.width), Math.round(box.height)]});
    }

    // Moving content: video that plays by itself, and animations that never end.
    const videos = [...document.querySelectorAll('video[autoplay]')].filter(shown).slice(0, 10)
        .map(element => ({...identify(element), controls: element.hasAttribute('controls'), muted: element.muted || element.hasAttribute('muted')}));
    const audios = [...document.querySelectorAll('audio[autoplay]')].slice(0, 10).map(identify);
    // <blink> no longer blinks in any browser, so only <marquee> moves.
    const marquees = [...document.querySelectorAll('marquee')].filter(shown).slice(0, 10).map(identify);

    // A star or "(required)" in the label, but nothing tells a screen reader the field is required.
    const required = [];
    for (const field of document.querySelectorAll('input, select, textarea')) {
        if (required.length >= 40 || !shown(field) || ['hidden', 'submit', 'button', 'reset', 'image'].includes(field.type)) continue;
        if (field.required || field.getAttribute('aria-required') === 'true') continue;
        const words = squash([...(field.labels || [])].map(label => label.textContent).join(' '));
        if (/\*|\(required\)|\brequired\b/i.test(words)) required.push({...identify(field), label: words.slice(0, 60)});
    }
    // A pause or stop button of the page's own. Whole words only: "Desktop" isn't a stop button.
    const pause = [...document.querySelectorAll('button, [role="button"], a')].some(element => shown(element) && /\b(pause|stop)\b/i.test(
        squash(element.getAttribute('aria-label')) + ' ' + squash(element.getAttribute('title')) + ' ' + text(element)));
    return {jumps, unreachable: [...unreachable, ...pointers], tiny, videos, audios, marquees, required, pause,
            focusables: targets.filter(focusable).length};
}"""

# Animations that run for ever on something big enough to notice.
_MOTION = r"""() => {
""" + _HELPERS + r"""
    const seen = new Set();
    const found = [];
    for (const animation of document.getAnimations()) {
        const target = animation.effect?.target;
        const timing = animation.effect?.getComputedTiming?.();
        if (!target || seen.has(target) || animation.playState !== 'running' || !timing || timing.iterations !== Infinity) continue;
        const element = target instanceof Element ? target : target.parentElement;
        if (!element || !shown(element)) continue;
        const box = element.getBoundingClientRect();
        if (box.width * box.height < 120 * 60 && !text(element)) continue;  // a small spinner
        // A loading placeholder: the grey shimmer a page shows until its scripts fill it in. A copy
        // has no scripts, so it never stops, but it holds nothing to read.
        if (!text(element) && !element.querySelector('img, svg, video, canvas, picture')
            && /skeleton|shimmer|placeholder|loading/i.test(String(element.className?.baseVal ?? element.className))) continue;
        seen.add(target);
        found.push({...identify(element), size: [Math.round(box.width), Math.round(box.height)],
                    animation: animation.animationName || animation.id || ''});
        if (found.length >= 20) break;
    }
    return found;
}"""

# What sticks out sideways once the window is 320 pixels wide.
_REFLOW = r"""(width) => {
""" + _HELPERS + r"""
    const page = document.scrollingElement || document.documentElement;
    const scrolls = page.scrollWidth > width + 16;  // a few pixels of overflow is left out
    const sideways = element => {
        for (let node = element.parentElement; node && node !== document.body; node = node.parentElement) {
            const style = getComputedStyle(node);
            if (['auto', 'scroll'].includes(style.overflowX) || ['table', 'pre'].includes(node.localName)) return true;
            if (['hidden', 'clip'].includes(style.overflowX)) return true;  // cut off, but not making the page scroll
        }
        return false;
    };
    const wide = [];
    if (scrolls && document.body) {
        for (const element of document.body.querySelectorAll('*')) {
            if (['script', 'style', 'br'].includes(element.localName) || !shown(element)) continue;
            const box = element.getBoundingClientRect();
            if (box.right <= width + 4 || box.width <= 0 || box.left >= width) continue;
            if (['fixed'].includes(getComputedStyle(element).position) || sideways(element)) continue;
            if ([...element.children].some(child => child.getBoundingClientRect().right > width + 4 && shown(child))) continue;
            if (['table', 'pre', 'code', 'video', 'canvas', 'iframe', 'svg'].includes(element.localName)) continue;
            wide.push({...identify(element), width: Math.round(box.width)});
            if (wide.length >= 12) break;
        }
    }
    // A copy with its scripts removed keeps the pixel sizes those scripts set for the window it was copied
    // from. On the real page the scripts would size it again for a phone.
    const scriptless = !document.querySelector('script:not([type="application/ld+json"]):not([type="application/json"])');
    const px = value => parseFloat(value) || 0;
    const frozen = scrolls && scriptless && [...document.body.querySelectorAll('[style]')].some(element =>
        px(element.style.width) > width || px(element.style.minWidth) > width || px(element.style.left) > width);
    return {scrolls, scrollWidth: page.scrollWidth, wide, frozen};
}"""

# Text that gets cut off when people widen the spacing (WCAG 1.4.12's own values).
_CLIPPED = r"""() => {
""" + _HELPERS + r"""
    const found = [];
    for (const element of document.body ? document.body.querySelectorAll('*') : []) {
        if (!shown(element) || ['script', 'style', 'input', 'select', 'textarea', 'svg', 'img'].includes(element.localName)) continue;
        const style = getComputedStyle(element);
        if (!['hidden', 'clip'].includes(style.overflowY) && !['hidden', 'clip'].includes(style.overflowX)) continue;
        // Text the author already shortens with "…" or to a few lines, and pictures made of page parts hidden from screen readers.
        if (style.textOverflow === 'ellipsis' || (style.webkitLineClamp && style.webkitLineClamp !== 'none') || element.closest('[aria-hidden="true"], [role="img"], [role="presentation"]')) continue;
        if (!squash([...element.childNodes].filter(node => node.nodeType === 3).map(node => node.textContent).join(''))) continue;
        const box = element.getBoundingClientRect();
        if (box.width < 2 || box.height < 2) continue;
        if (element.scrollHeight > element.clientHeight + 2 || element.scrollWidth > element.clientWidth + 2) {
            found.push({...identify(element), key: `${element.localName}:${order.get(element)}`});
            if (found.length >= 60) break;
        }
    }
    return found;
}"""
_SPACING_CSS = ("* { line-height: 1.5 !important; letter-spacing: 0.12em !important; word-spacing: 0.16em !important; }"
                " p { margin-bottom: 2em !important; }")

# Send each form empty and watch what the page says back. Nothing leaves the browser: the
# sandbox refuses every request that isn't a plain GET, and a submit that would load a new
# page is cancelled here.
_FORM_PREPARE = r"""(index) => {
    const form = document.forms[index];
    window.__landmarkBefore = new Set();
    for (const node of document.querySelectorAll('body *')) {
        if (node.checkVisibility({visibilityProperty: true}) && node.childNodes.length) window.__landmarkBefore.add(node);
    }
    window.__landmarkCancel = event => event.preventDefault();
    window.addEventListener('submit', window.__landmarkCancel, true);
    for (const field of form.querySelectorAll('input:not([type="hidden"]):not([type="checkbox"]):not([type="radio"]):not([type="submit"]):not([type="button"]), textarea')) {
        field.value = '';
        field.dispatchEvent(new Event('input', {bubbles: true}));
    }
    const submit = form.querySelector('button:not([type="button"]):not([type="reset"]), input[type="submit"], input[type="image"]');
    if (!submit) return false;
    submit.click();
    return true;
}"""
_FORM_RESULT = r"""(index) => {
""" + _HELPERS + r"""
    window.removeEventListener('submit', window.__landmarkCancel, true);
    const form = document.forms[index];
    const words = /required|invalid|error|please|must|enter|missing|wrong|not valid|can't be blank|cannot be empty/i;
    const before = window.__landmarkBefore || new Set();
    const fresh = [...document.querySelectorAll('body *')].filter(node => !before.has(node)
        && node.checkVisibility({visibilityProperty: true}) && words.test(squash(node.textContent)) && squash(node.textContent).length < 200
        && ![...node.children].some(child => !before.has(child) && words.test(squash(child.textContent))));
    const nativeInvalid = [...form.elements].some(field => field.willValidate && !field.validity.valid) && !form.noValidate;
    const announced = node => Boolean(node.closest('[role="alert"], [role="status"], [aria-live="polite"], [aria-live="assertive"], output'));
    const linked = node => [...form.elements].some(field => {
        const ids = `${field.getAttribute('aria-describedby') || ''} ${field.getAttribute('aria-errormessage') || ''}`.split(/\s+/).filter(Boolean);
        return ids.some(id => { const target = document.getElementById(id); return target && (target === node || target.contains(node) || node.contains(target)); });
    });
    const invalidMarked = [...form.elements].some(field => field.getAttribute('aria-invalid') === 'true');
    const focusMoved = document.activeElement && (document.activeElement.getAttribute('aria-invalid') === 'true'
        || fresh.some(node => node.contains(document.activeElement)));
    const errors = fresh.slice(0, 5).map(node => ({text: squash(node.textContent).slice(0, 100), announced: announced(node), linked: linked(node)}));
    return {form: identify(form), nativeInvalid, errors, invalidMarked, focusMoved};
}"""


# Overlay widgets: scripts that promise to fix a site on the fly. 24% of the sites sued in the US in the
# first half of 2026 had one (EcomBack), and the US FTC fined one maker $1 million for overstating them.
WIDGETS = {"acsbapp.com": "accessiBe", "accessibe.com": "accessiBe", "userway.org": "UserWay", "audioeye.com": "AudioEye",
           "equalweb.com": "EqualWeb", "nagich.com": "EqualWeb", "reciteme.com": "Recite Me", "maxaccess.io": "Max Access",
           "essentialaccessibility.com": "eSSENTIAL Accessibility", "levelaccess.net": "Level Access",
           "accessibly.app": "Accessibly", "onthemap.com": "Accessibly", "allyable.com": "Allyable",
           "accessiway.com": "AccessiWay", "equally.ai": "Equally AI", "adally.com": "Adally", "enable.co.il": "Enable"}


def widgets(addresses):
    """The overlay widgets a page loaded, by the addresses it requested or mentions."""
    found = set()
    for address in addresses:
        host = (address.split("//", 1)[-1].split("/", 1)[0].split(":")[0] or "").lower()
        for domain, name in WIDGETS.items():
            if host == domain or host.endswith("." + domain):
                found.add(name)
    return sorted(found)


def _finding(kind, key, title, detail, person, where="", suggestion=None, **extra):
    finding = {"key": key, "kind": kind, "title": title, "detail": detail, "person": person, "where": where,
               "rule": RULES[kind], "source": "behaviour", **extra}
    if suggestion:
        finding["suggestion"] = {"value": None, "canApply": False, "basis": "how the page behaved", "summary": suggestion}
    return finding


def _walk(page, read_focus, looks=LOOKS, deadline=None):
    """Press Tab through the page. Returns the stops, whether focus got stuck, and focus indicators that can't be seen."""
    from playwright.sync_api import Error

    page.evaluate("() => { document.activeElement?.blur?.(); window.scrollTo(0, 0); }")
    stops, invisible, stuck, compared = [], [], None, 0
    seen = {}
    for step in range(STEPS):
        if deadline and monotonic() > deadline:
            break
        page.keyboard.press("Tab")
        here = read_focus()
        if here is None:
            if stops:
                break
            continue
        key = f'{here["tag"]}:{here["tagIndex"]}'
        if key in seen:
            first = seen[key]
            loop = stops[first:]
            # Going round inside an open dialog is right. Going round anywhere else, before the end of the page, is a trap.
            # Focus inside a frame (often an advert) moves through a page Landmark can't see, so that isn't evidence of a trap.
            framed_loop = any(stop.get("tag") in ("iframe", "frame", "object", "embed") for stop in loop)
            if (len(loop) < max(3, len(stops) // 3) and not all(stop["inDialog"] for stop in loop) and here["tabIndex"] >= 0
                    and not framed_loop):
                stuck = {"where": here, "loop": [stop["snippet"] for stop in loop][:5]}
            break
        seen[key] = len(stops)
        stops.append(here)
        # Focus in a frame (often an advert) moves into another page, which draws its own focus.
        framed = here.get("tag") in ("iframe", "frame", "object", "embed")
        if compared < looks and not framed and here["inView"] and not here["covered"] and here["box"][2] > 0 and here["box"][3] > 0:
            compared += 1
            try:
                visible = _indicator(page, here)
            except Error:
                visible = True
            if not visible:
                invisible.append(here)
    return stops, stuck, invisible


_RING_AREA = r"""() => {
    const element = document.activeElement;
    if (!element) return null;
    let box = element.getBoundingClientRect();
    const area = Math.max(box.width * box.height, 1);
    for (let node = element.parentElement, level = 0; node && node !== document.body && level < 3; node = node.parentElement, level += 1) {
        const around = node.getBoundingClientRect();
        if (around.width * around.height > area * 8 || around.width * around.height > innerWidth * innerHeight / 4) break;
        box = around;
    }
    return [box.left, box.top, box.width, box.height];
}"""


# Whether the focused control is what a person would see at its own place on the screen.
_IN_VIEW = """() => {
    const element = document.activeElement;
    if (!element || element === document.body) return false;
    const box = element.getBoundingClientRect();
    return [[0.5, 0.5], [0.2, 0.5], [0.8, 0.5]].some(([across, down]) => {
        const x = box.left + box.width * across, y = box.top + box.height * down;
        if (x < 0 || y < 0 || x >= innerWidth || y >= innerHeight) return false;
        const hit = document.elementFromPoint(x, y);
        return !!hit && (hit === element || element.contains(hit) || hit.contains(element));
    });
}"""


# What a focus style usually changes on the control itself. If any of it differs between focused and not,
# the page draws a focus indicator, whatever the pictures say.
_FOCUS_STYLE = """() => {
    const element = document.activeElement;
    if (!element || element === document.body) return '';
    const style = getComputedStyle(element);
    const outline = style.outlineStyle === 'none' || parseFloat(style.outlineWidth) === 0 ? 'none'
        : `${style.outlineStyle} ${style.outlineWidth} ${style.outlineColor}`;
    return [outline, style.boxShadow, style.textDecorationLine, style.backgroundColor, style.borderColor,
            style.borderWidth, style.color].join('|');
}"""


def _indicator(page, here):
    """True when focusing the element changes what it looks like: compare its pixels focused and not."""
    left, top, width, height = here["box"]
    size = page.viewport_size or {"width": 1280, "height": 720}
    # Many sites draw the ring on the card around a control (":has(:focus-visible)"), outside the control itself,
    # so the picture takes in the nearest parents that aren't much bigger than it.
    try:
        left, top, width, height = page.evaluate(_RING_AREA) or here["box"]
    except Exception:
        pass
    clip = {"x": max(left - 6, 0), "y": max(top - 6, 0)}
    clip["width"] = min(width + 12, size["width"] - clip["x"])
    clip["height"] = min(height + 12, size["height"] - clip["y"])
    if clip["width"] <= 2 or clip["height"] <= 2:
        return True
    # A cookie dialog or another layer over the control would make both pictures the same. Then the
    # pictures can't say anything, so the control isn't reported.
    try:
        if not page.evaluate(_IN_VIEW):
            return True
    except Exception:
        return True
    focused_style = page.evaluate(_FOCUS_STYLE)
    focused = page.screenshot(clip=clip, animations="disabled", caret="hide")
    handle = page.evaluate_handle("() => document.activeElement")
    page.evaluate("element => element.blur()", handle)
    plain = page.screenshot(clip=clip, animations="disabled", caret="hide")
    plain_style = page.evaluate("""(element) => {
        const style = getComputedStyle(element);
        const outline = style.outlineStyle === 'none' || parseFloat(style.outlineWidth) === 0 ? 'none'
            : `${style.outlineStyle} ${style.outlineWidth} ${style.outlineColor}`;
        return [outline, style.boxShadow, style.textDecorationLine, style.backgroundColor, style.borderColor,
                style.borderWidth, style.color].join('|');
    }""", handle)
    page.evaluate("element => element.focus()", handle)
    if focused_style and focused_style != plain_style:
        return True
    return sha256(focused).digest() != sha256(plain).digest()


def run(page, *, live=False, forms=True, budget=30):
    """Run every behaviour test on an open page. Returns the observations, without judging them.

    ``budget`` is in seconds: a heavy page gets fewer Tab presses and pictures rather than no answer.
    """
    from playwright.sync_api import Error

    from . import truth

    deadline = monotonic() + budget
    page.set_default_timeout(5000)
    observed = {"live": live, "complete": True}
    size = page.viewport_size or {"width": 1280, "height": 720}
    try:
        observed["truth"] = truth.collect(page, live=live, deadline=monotonic() + budget / 3)
    except Error:
        observed["truth"] = None
    try:
        observed["facts"] = page.evaluate(_FACTS)
    except Error:
        observed["facts"] = None
    try:
        stops, stuck, invisible = _walk(page, lambda: page.evaluate(_FOCUS), deadline=monotonic() + budget / 3)
        observed["keyboard"] = {"stops": len(stops), "stuck": stuck, "invisible": invisible[:30],
                                "covered": [stop for stop in stops if stop["covered"]][:20],
                                "scripted": bool(invisible) and page.evaluate(_SCRIPTED_FOCUS)}
    except Error:
        observed["keyboard"] = None
    try:
        observed["motion"] = page.evaluate(_MOTION)
        page.emulate_media(reduced_motion="reduce")
        page.wait_for_timeout(200)
        observed["motionReduced"] = page.evaluate(_MOTION)
        page.emulate_media(reduced_motion="no-preference")
    except Error:
        observed["motion"] = observed["motionReduced"] = None
    try:
        before = {item["key"] for item in page.evaluate(_CLIPPED)}
        page.evaluate("(css) => { const tag = document.createElement('style'); tag.id = 'landmark-spacing'; "
                      "tag.textContent = css; document.documentElement.append(tag); }", _SPACING_CSS)
        observed["spacing"] = [item for item in page.evaluate(_CLIPPED) if item["key"] not in before][:20]
        page.evaluate("() => document.getElementById('landmark-spacing')?.remove()")
    except Error:
        observed["spacing"] = None
    try:
        page.set_viewport_size({"width": NARROW, "height": 640})
        page.wait_for_timeout(150)
        observed["reflow"] = page.evaluate(_REFLOW, NARROW)
    except Error:
        observed["reflow"] = None
    finally:
        try:
            page.set_viewport_size(size)
        except Error:
            pass
    observed["forms"] = _forms(page) if forms and live and monotonic() < deadline else []
    observed["complete"] = monotonic() < deadline
    return observed


def _forms(page, limit=4):
    from playwright.sync_api import Error

    results = []
    try:
        count = page.evaluate("() => document.forms.length")
    except Error:
        return results
    for index in range(min(count, limit)):
        try:
            if not page.evaluate("(index) => { const form = document.forms[index]; return form.checkVisibility() && "
                                 "[...form.elements].some(field => field.checkVisibility() && /text|email|tel|password|search|number/.test(field.type || field.localName)); }", index):
                continue
            url = page.url
            if not page.evaluate(_FORM_PREPARE, index):
                continue
            page.wait_for_timeout(700)
            if page.url != url:
                break  # the page moved on; leave it alone
            results.append(page.evaluate(_FORM_RESULT, index))
        except Error:
            continue
    return results


def findings(observed):
    """Turn what the browser saw into findings for a person. Every one says what to do about it."""
    if not observed:
        return []
    found = []
    facts = observed.get("facts") or {}
    keyboard = observed.get("keyboard") or {}
    if keyboard.get("stuck"):
        where = keyboard["stuck"]["where"]
        found.append(_finding("trap", "trap", "Keyboard focus gets stuck",
                              f"Pressing Tab goes round the same {len(keyboard['stuck']['loop'])} controls and never reaches the rest of the page. "
                              "Someone who can’t use a mouse is trapped.",
                              "A person should make Tab and Escape lead out of this part of the page.", where["snippet"],
                              "Let Tab move on, or Escape close it, and return focus to where it was."))
    # When the site draws focus with scripts that don't run here, an unchanged look isn't a finding.
    # On a live site, or a copy of one, rings that fade in or sit on a parent card can be missed for one or two controls, so only a
    # pattern (three or more) is reported there. Fewer alarms, and each one is worth a look.
    invisible = keyboard.get("invisible") or []
    if keyboard.get("scripted") or ((observed.get("live") or observed.get("copy")) and len(invisible) < 3):
        invisible = []
    for index, item in enumerate(invisible):
        found.append(_finding("focus", f"focus:{item['tag']}:{item['tagIndex']}", "You can’t see where the keyboard is",
                              f"When “{item['name'] or item['tag']}” has keyboard focus it looks exactly the same as when it doesn’t, "
                              "so keyboard users lose their place.",
                              "A person should give it a visible focus style.", item["snippet"],
                              "Add a :focus-visible style, such as a 2px outline with a 2px offset in a color with 3:1 contrast."))
    for item in keyboard.get("covered") or []:
        found.append(_finding("obscured", f"obscured:{item['tag']}:{item['tagIndex']}", "Something covers the control in focus",
                              f"When “{item['name'] or item['tag']}” has keyboard focus, a fixed bar ({item['covered']}) hides it completely.",
                              "A person should keep focused controls clear of sticky headers and banners.", item["snippet"],
                              "Add scroll-padding to the page that matches the sticky bar’s height."))
    for item in facts.get("jumps") or []:
        found.append(_finding("order", f"order:{item['tag']}:{item['tagIndex']}", "Focus jumps out of order",
                              f"tabindex greater than 0 on “{item['name'] or item['tag']}” makes the keyboard visit it before everything else.",
                              "A person should remove the positive tabindex.", item["snippet"],
                              "Use tabindex=\"0\", and put the element where it belongs in the code."))
    for item in facts.get("unreachable") or []:
        found.append(_finding("keyboard", f"keyboard:{item['tag']}:{item['tagIndex']}", "A control only works with a mouse",
                              f"“{item['name'] or item['tag']}” has {item['why']}, so it looks clickable, but the keyboard never stops on it.",
                              "A person should check whether it does something, and if so make it a real button or link.", item["snippet"],
                              "Use <button> or <a href>, or add tabindex=\"0\" and Enter and Space key handlers."))
    for item in facts.get("tiny") or []:
        width, height = item["size"]
        found.append(_finding("target", f"target:{item['tag']}:{item['tagIndex']}", "A target is too small to tap",
                              f"“{item['name'] or item['tag']}” is {width} by {height} pixels and sits close to other controls. "
                              "People with tremors, or using a phone, hit the wrong one.",
                              "A person should make it at least 24 by 24 pixels, or give it more space.", item["snippet"],
                              "Set min-width and min-height to 24px, or add padding."))
    for item in facts.get("videos") or []:
        # The page's own pause button counts, as the video's built-in controls do.
        if not item["controls"] and not facts.get("pause"):
            found.append(_finding("motion", f"motion:{item['tag']}:{item['tagIndex']}", "A video plays by itself and can’t be paused",
                                  "Moving pictures that start on their own distract people with attention or reading difficulties.",
                                  "A person should add controls, or stop it after 5 seconds.", item["snippet"],
                                  "Add the controls attribute, or a pause button."))
        if not item["muted"]:
            found.append(_finding("audio", f"audio:{item['tag']}:{item['tagIndex']}", "Sound plays by itself",
                                  "Sound that starts on its own talks over a screen reader.",
                                  "A person should mute it by default.", item["snippet"], "Add the muted attribute."))
    for item in facts.get("audios") or []:
        found.append(_finding("audio", f"audio:{item['tag']}:{item['tagIndex']}", "Sound plays by itself",
                              "Sound that starts on its own talks over a screen reader.",
                              "A person should make it start only when asked.", item["snippet"], "Remove autoplay."))
    for item in facts.get("marquees") or []:
        found.append(_finding("motion", f"motion:{item['tag']}:{item['tagIndex']}", "Text keeps moving",
                              "Scrolling or blinking text can’t be read by many people and can’t be stopped.",
                              "A person should make it still.", item["snippet"], "Replace it with plain text."))
    moving = observed.get("motion") or []
    # A row of cards that all move is one problem with one fix (a pause button, or one media query),
    # so the page gets one finding for each, naming a few examples, rather than one per card.
    def examples(items):
        named = ", ".join(f"“{item['name'] or item['tag']}” ({item['size'][0]} by {item['size'][1]} pixels)" for item in items[:3])
        more = len(items) - 3
        return named + (f" and {more} more" if more > 0 else "")
    if moving and not facts.get("pause"):
        found.append(_finding("motion", f"motion:{moving[0]['tag']}:{moving[0]['tagIndex']}", "Something moves for ever, with no way to pause it",
                              f"{examples(moving)} never {'stops' if len(moving) == 1 else 'stop'} moving, and the page has no pause button.",
                              "A person should add a pause button, or stop it after 5 seconds.", moving[0]["snippet"],
                              "Add a pause button, or limit the animation to a few runs."))
    still = {(item["tag"], item["tagIndex"]) for item in observed.get("motionReduced") or []}
    ignoring = [item for item in moving if (item["tag"], item["tagIndex"]) in still]
    if ignoring:
        found.append(_finding("animation", f"animation:{ignoring[0]['tag']}:{ignoring[0]['tagIndex']}", "It ignores “reduce motion”",
                              f"People who get dizzy or sick from movement turn on “reduce motion”. {examples(ignoring)} still "
                              f"{'moves' if len(ignoring) == 1 else 'move'}.",
                              "A person should stop it when reduced motion is asked for.", ignoring[0]["snippet"],
                              "Wrap the animation in @media (prefers-reduced-motion: no-preference)."))
    reflow = observed.get("reflow") or {}
    if reflow.get("scrolls") and reflow.get("wide"):
        parts = ", ".join(f"“{item['name'] or item['tag']}” ({item['width']}px)" for item in reflow["wide"][:3])
        found.append(_finding("reflow", "reflow", "Zoomed in, the page scrolls sideways",
                              f"At 400% zoom (a 320-pixel-wide window) the page is {reflow['scrollWidth']} pixels wide, so people who zoom "
                              "have to scroll both ways to read every line." + (f" The widest parts: {parts}." if parts else "")
                              + (" This copy has no scripts but keeps pixel widths in its style attributes, which a page’s scripts "
                                 "often set for the window it was copied from. Check it at 400% zoom on the real page."
                                 if reflow.get("frozen") else ""),
                              "A person should let these parts wrap or shrink on narrow screens.",
                              reflow["wide"][0]["snippet"] if reflow.get("wide") else "",
                              "Use max-width: 100%, flex-wrap and relative widths instead of fixed pixel widths."))
    for item in observed.get("spacing") or []:
        found.append(_finding("spacing", f"spacing:{item['tag']}:{item['tagIndex']}", "Text is cut off when spacing is wider",
                              f"With the wider letter, word and line spacing that people with dyslexia use, “{item['name'] or item['tag']}” is cut off.",
                              "A person should let this box grow with its text.", item["snippet"],
                              "Replace a fixed height with min-height, or remove overflow: hidden."))
    for item in facts.get("required") or []:
        found.append(_finding("required", f"required:{item['tag']}:{item['tagIndex']}", "A required field only says so with a star",
                              f"The label “{item['label']}” marks it as required, but a screen reader isn’t told.",
                              "A person should mark the field as required in the code.", item["snippet"],
                              "Add the required attribute (or aria-required=\"true\")."))
    for index, form in enumerate(observed.get("forms") or []):
        quiet = [error for error in form["errors"] if not error["announced"] and not error["linked"]]
        if form["errors"] and quiet and not form["invalidMarked"] and not form["focusMoved"]:
            found.append(_finding("errors", f"errors:{index}", "Form errors appear, but a screen reader isn’t told",
                                  f"Sending the form empty shows “{quiet[0]['text']}”, but nothing announces it, links it to its field "
                                  "or moves focus to it. A blind person presses Send and hears nothing.",
                                  "A person should announce errors and link them to their fields.", form["form"]["snippet"],
                                  "Put errors in a role=\"alert\" region, set aria-invalid=\"true\" and point aria-describedby at the message."))
    return found


def summary(observed):
    """What was tested, so a report can say what was and wasn't checked."""
    if not observed:
        return None
    keyboard = observed.get("keyboard") or {}
    facts = observed.get("facts") or {}
    return {"live": observed.get("live", False), "tabStops": keyboard.get("stops", 0), "focusables": facts.get("focusables", 0),
            "focusByScript": len(keyboard.get("invisible") or []) if keyboard.get("scripted") else 0,
            "forms": len(observed.get("forms") or []), "reflow": observed.get("reflow") is not None,
            "spacing": observed.get("spacing") is not None, "motion": observed.get("motion") is not None}


def check_static(source):
    """Run the behaviour tests on a static copy, in a fresh offline browser."""
    from playwright.sync_api import Error, sync_playwright
    from .browser import BrowserUnavailable, _HEADERS, launch, open_fixture

    try:
        with sync_playwright() as playwright:
            browser = launch(playwright)
            try:
                context = browser.new_context(java_script_enabled=False, offline=True, service_workers="block",
                                              viewport={"width": 1280, "height": 720})
                try:
                    page = open_fixture(context, source, _HEADERS)
                    observed = run(page, live=False)
                    # A copy of someone's site (from Lens or a saved page) has lost the scripts that may draw its rings.
                    observed["copy"] = "<!-- Static copy of " in source[:2000]
                    return observed
                finally:
                    context.close()
            finally:
                browser.close()
    except (Error, OSError) as exc:
        raise BrowserUnavailable("Chromium could not complete the behaviour checks.") from exc


def screenshot_b64(png):
    return b64encode(png).decode("ascii")
