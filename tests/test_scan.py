import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from landmark import scan
from landmark.library import Library
from landmark.storage import RunStore
from landmark.workflow import Workflow, WorkflowError, load_cases


ROOT = Path(__file__).resolve().parents[1]
SAMPLE = (ROOT / "web/samples/newsletter.html").read_text()


def field(index, label="", named=False, **extra):
    return {"index": index, "tag": "input", "type": "text", "id": "", "name": None, "placeholder": None,
            "label": label, "named": named, "snippet": "<input>", **extra}


def state(fields, **audit):
    return {"audit": {"fields": fields, "images": [], "links": [], "contrast": [], "lang": "en", **audit},
            "name": {"buttons": 0, "unnamed": 0}}


class LabelPlanTests(unittest.TestCase):
    def test_connects_a_visible_label_written_before_its_field(self):
        source = '<form><label>Full name</label><input type="text" name="name"></form>'
        findings, patched, details = scan.plan(source, state([field(0)]), [])
        self.assertEqual(patched, '<form><label for="full-name">Full name</label>'
                                  '<input type="text" name="name" id="full-name"></form>')
        self.assertEqual(details["labels"], {"0": "Full name"})
        self.assertIn("fix", findings[0])

    def test_reuses_an_existing_id_and_keeps_self_closing_tags_valid(self):
        source = '<form><label>Email</label><input type="email" id="email" /><label>Phone</label><input type="tel" /></form>'
        _, patched, _ = scan.plan(source, state([field(0), field(1)]), [])
        self.assertEqual(patched, '<form><label for="email">Email</label><input type="email" id="email" />'
                                  '<label for="phone">Phone</label><input type="tel" id="phone" /></form>')

    def test_connects_labels_written_after_their_choices(self):
        source = '<p><input type="radio"><label>Yes</label><input type="radio"><label>No</label></p>'
        _, patched, details = scan.plan(source, state([field(0), field(1)]), [])
        self.assertEqual(details["labels"], {"0": "Yes", "1": "No"})
        self.assertIn('<input type="radio" id="yes"><label for="yes">', patched)

    def test_a_label_between_two_fields_is_never_guessed(self):
        source = '<p><input type="text"><label>Name</label><input type="text"></p>'
        findings, patched, _ = scan.plan(source, state([field(0), field(1)]), [])
        self.assertIsNone(patched)
        self.assertIn("could belong to another field", findings[0]["person"])

    def test_new_ids_never_collide_with_existing_ones(self):
        source = '<div id="name"></div><form><label>Name</label><input type="text"></form>'
        _, patched, _ = scan.plan(source, state([field(0)]), [])
        self.assertIn('<label for="name-2">Name</label><input type="text" id="name-2">', patched)

    def test_only_fields_the_browser_confirmed_unnamed_are_edited(self):
        source = '<form><label>Name</label><input type="text"><label>City</label><input type="text"></form>'
        _, patched, details = scan.plan(source, state([field(0, label="Name"), field(1)]), [])
        self.assertNotIn('for="name"', patched)
        self.assertEqual(details["labels"], {"1": "City"})

    def test_a_field_without_a_visible_label_is_left_for_a_person(self):
        source = '<form><input type="text" placeholder="Postcode"></form>'
        findings, patched, _ = scan.plan(source, state([field(0, placeholder="Postcode")]), [])
        self.assertIsNone(patched)
        self.assertIn("person", findings[0])
        self.assertIn("Postcode", findings[0]["detail"])
        self.assertEqual(findings[0]["title"], "A form field has only a placeholder")

    def test_never_guesses_names_for_images_links_buttons_colors_or_language(self):
        findings, patched, _ = scan.plan("<main></main>", {
            "audit": {"fields": [], "images": [{"index": 0, "snippet": "<img>"}],
                      "links": [{"index": 2, "snippet": "<a>"}], "lang": "",
                      "contrast": [{"index": 4, "text": "faint", "ratio": 2.3, "needed": 4.5, "snippet": "<p>"}]},
            "name": {"buttons": 1, "unnamed": 1}}, ["name"])
        self.assertIsNone(patched)
        self.assertEqual({finding["kind"] for finding in findings}, {"image", "link", "button", "lang", "contrast"})
        self.assertTrue(all("person" in finding and "fix" not in finding for finding in findings))


class HeadingRuleTests(unittest.TestCase):
    def test_a_title_before_every_form_is_promoted_even_with_a_second_form(self):
        from landmark.repairs import propose_repairs
        source = ('<main><div><h2>Checkout form</h2></div><form class="promo"><input></form>'
                  '<form><input></form></main>')
        self.assertIn('<h1 class="h2">Checkout form</h1>', propose_repairs(source)["heading"])

    def test_a_form_before_the_title_still_blocks_the_fix(self):
        from landmark.repairs import propose_repairs
        source = '<main><form><input></form><h2>Checkout form</h2><form><input></form></main>'
        self.assertIsNone(propose_repairs(source).get("heading"))


class PageImportTests(unittest.TestCase):
    def test_accepts_a_real_page_with_styles_images_and_links(self):
        with TemporaryDirectory() as directory:
            entry = Library(directory).add_page({"title": "Newsletter", "filename": "newsletter.html", "html": SAMPLE})
        self.assertEqual((entry["kind"], entry["component"]), ("page", "Your page"))
        self.assertNotIn("savedFrom", entry)

    def test_remembers_where_a_saved_real_site_came_from(self):
        sample = Path(__file__).resolve().parents[1] / "web" / "samples" / "aakanksha-portfolio.html"
        with TemporaryDirectory() as directory:
            entry = Library(directory).add_page({"title": "Portfolio", "filename": "aakanksha-portfolio.html",
                                                 "html": sample.read_text(encoding="utf-8")})
        self.assertEqual((entry["savedFrom"], entry["savedOn"]), ("https://www.aakankshasingh.tech/", "2026-12-12"))

    def test_refuses_anything_that_runs_code(self):
        pages = ['<script>alert(1)</script>', '<button onclick="go()">Go</button>',
                 '<a href="javascript:go()">Go</a>', '<iframe src="https://example.com"></iframe>',
                 '<a href="data:text/html,x">Go</a>', '<img src="data:image/svg+xml,<svg onload=go()>" alt="">']
        with TemporaryDirectory() as directory:
            library = Library(directory)
            for html in pages:
                with self.subTest(html=html), self.assertRaises(ValueError):
                    library.add_page({"title": "Page", "filename": "page.html", "html": html})

    def test_a_picture_written_into_the_page_is_not_code(self):
        with TemporaryDirectory() as directory:
            entry = Library(directory).add_page({"title": "Shop", "filename": "shop.html",
                                                 "html": '<img src="data:image/gif;base64,R0lGODlhAQABAAAAACw=">'})
        self.assertEqual(entry["component"], "Your page")


@unittest.skipUnless(os.getenv("LANDMARK_TEST_CHROMIUM") == "1", "set LANDMARK_TEST_CHROMIUM=1 for real Chromium checks")
class ChromiumPageCheckTests(unittest.TestCase):
    def check(self, html):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        library = Library(directory.name)
        workflow = Workflow(RunStore(directory.name), load_cases(ROOT / "cases"), library=library)
        case = library.add_page({"title": "Newsletter", "filename": "newsletter.html", "html": html})
        return workflow, workflow.scan_page(case["id"])

    def test_finds_fixes_and_proves_the_sample_page(self):
        workflow, run = self.check(SAMPLE)
        self.assertEqual(run["status"], "proposed")
        kinds = sorted(finding["kind"] for finding in run["findings"])
        self.assertEqual(kinds, ["contrast", "contrast", "heading", "image", "label", "label", "label", "lang", "link", "placeholder"])
        self.assertEqual(sum("fix" in finding for finding in run["findings"]), 4)
        verified = workflow.approve(run["id"], run["digest"])
        self.assertEqual(verified["status"], "verified", verified["after"])
        self.assertTrue(all(check["passed"] for check in verified["after"]))
        fixed = workflow.get_source(run["id"])
        self.assertIn('<label for="full-name">Full name</label>', fixed)
        self.assertIn('<select name="genre" id="favourite-genre">', fixed)
        markdown = workflow.pull_request(run["id"])
        self.assertIn("## Still needs a person", markdown)
        self.assertIn("An image has no description", markdown)

    def test_the_fresh_browser_rejects_a_fix_that_changes_how_the_page_looks(self):
        # Without a .h2 rule, promoting the title to h1 would make it bigger. The recheck must catch it.
        html = SAMPLE.replace("h2, .h2 {", "h2 {")
        workflow, run = self.check(html)
        failed = workflow.approve(run["id"], run["digest"])
        self.assertEqual(failed["status"], "failed")
        self.assertFalse(next(check for check in failed["after"] if check["label"] == "Title typography")["passed"])
        self.assertIsNone(workflow.store.source(run["id"]))

    def test_patterns_from_a_big_shop_are_not_reported_as_problems(self):
        # Seen on amazon.com: a shortcut menu the page moves through with the arrow keys, key names shortened
        # on screen, a count beside the word Cart, and headings written twice.
        html = ('<!doctype html><html lang="en"><head><title>Shop</title></head><body>'
                '<nav aria-label="Shortcuts"><h2>Skip to</h2><ul>'
                '<li><a role="link" tabindex="-1" aria-label="Cart, shift, option, c">Cart shift + opt + C</a></li>'
                '<li><a role="link" tabindex="-1" aria-label="Home, shift, option, h">Home shift + opt + H</a></li>'
                '<li><button tabindex="-1" aria-label="Show shortcuts, shift, option, z">Show shortcuts shift + opt + Z</button></li>'
                '</ul></nav><header><a href="/cart" aria-label="0 items in cart">0 Cart</a></header>'
                '<main><h1>Deals</h1><section><h2><span>Home finds</span><span>Home finds</span></h2>'
                '<a href="/a" aria-label="Kitchen"><span>Kitchen</span><span>Kitchen</span></a></section></main></body></html>')
        _, run = self.check(html)
        self.assertEqual([finding["title"] for finding in run["findings"] if finding["kind"] in ("labelname", "keyboard")], [])

    def test_patterns_from_news_and_payment_sites_are_not_reported(self):
        # Seen on bbc.com, stripe.com and superlinked.com: the same page linked as "/sport" and in full, story
        # links in cards with their own headings, names that keep most of the words on screen, and a cookie bar.
        rows = "".join(f"<p>Paragraph {n}</p>" for n in range(60))
        html = ('<!doctype html>\n<!-- Static copy of https://news.example/, saved 2026-12-18 for an accessibility demo. -->'
                '<html lang="en"><head><title>News</title></head><body><main><h1>News</h1>'
                '<nav><a href="/sport">Sport</a></nav><div><a href="https://www.news.example/sport/?utm_source=x">Sport</a></div>'
                '<div class="card"><h3>Hertz</h3><a href="/customers/hertz">Read the story</a></div>'
                '<div class="card"><h3>URBN</h3><a href="/customers/urbn">Read the story</a></div>'
                '<a href="/customers/hertz" aria-label="Read Hertz\'s story">Read the story</a>'
                f'{rows}<a href="/last">Last link</a></main>'
                '<div id="cookie-banner" style="position:fixed;bottom:0;left:0;right:0;height:300px;background:#fff">'
                '<p>We use cookies.</p></div></body></html>')
        _, run = self.check(html)
        self.assertEqual([finding["kind"] for finding in run["findings"] if finding["kind"] in ("samelink", "labelname", "obscured")], [])

    def test_patterns_from_popular_sites_are_not_reported(self):
        # Seen while tuning on popular sites (evaluation/real-sites.json): two "Privacy policy" links to
        # different addresses, a logo whose SVG holds a <style>, tabs that each sit in their own <li> with one
        # in the Tab order, a card covered by a see-through link, links hidden for screen readers and a line
        # of short footer links, a <blink>, a large sign-in layer, and text the author shortens with "…".
        tabs = "".join(f'<li><a href="#s{n}" role="tab" tabindex="{0 if n == 1 else -1}">Item {n}</a></li>' for n in range(1, 5))
        footer = "".join(f'<li style="height:18px;line-height:18px"><a href="/f{n}" style="font-size:13px">Footer {n}</a></li>'
                         for n in range(6))
        html = ('<!doctype html><html lang="en"><head><title>Popular</title><style>'
                '.sr { position:absolute; width:1px; height:1px; overflow:hidden; clip:rect(0 0 0 0); }'
                '.card { position:relative; width:300px; height:120px; } .card .over { position:absolute; inset:0; }'
                '.card .media { cursor:pointer; width:100px; height:60px; background:#ddd; }'
                '.cut { width:60px; overflow:hidden; white-space:nowrap; text-overflow:ellipsis; display:block; }'
                '</style></head><body><header><a href="/" aria-label="Example Health, home page">'
                '<svg width="40" height="20" aria-hidden="true"><style>.cls-1 { fill: rgb(0, 147, 213); }</style>'
                '<rect class="cls-1" width="40" height="20"/></svg></a></header><main><h1>Popular</h1>'
                '<a href="/legal/privacy">Privacy policy</a> <a href="https://help.example/privacy">Privacy policy</a>'
                f'<ul role="tablist">{tabs}</ul>'
                '<div class="card"><a class="over" href="/story" aria-label="A story"></a><div class="media"></div></div>'
                '<a class="sr" href="/dpa" tabindex="-1">DPA</a>'
                f'<ul style="list-style:none;padding:0">{footer}</ul>'
                '<blink>New</blink><span class="cut">A long campaign name that is cut</span>'
                '</main></body></html>')
        _, run = self.check(html)
        kinds = [finding["kind"] for finding in run["findings"]
                 if finding["kind"] in ("samelink", "labelname", "keyboard", "target", "motion", "spacing")]
        self.assertEqual(kinds, [], run["findings"])

    def test_patterns_from_the_held_out_sites_are_not_reported(self):
        # False alarms found on the held-out sites (evaluation/real-sites.json), fixed after that measurement:
        # "Get started" links that differ only by a tracking value and a country copy, an autoplaying video
        # with the page's own pause button, text set to font-size 0, text turned white by a filter, words beside a menu button, and text shortened with line-clamp.
        html = ('<!doctype html><html lang="en"><head><title>Held out</title><style>'
                '.clamp { width:120px; height:2.4em; line-height:1.2em; overflow:hidden; display:-webkit-box;'
                ' -webkit-box-orient:vertical; -webkit-line-clamp:2; }'
                '.dark { background:#1e1f21; padding:8px; } .white { filter:brightness(0) invert(1); }'
                '.hint { cursor:pointer; }'
                '</style></head><body><div id="overlays"><main><h1>Held out</h1>'
                '<nav><a href="https://example.com/get-started?entry_point=nav_menu">Get started</a></nav>'
                '<section><a href="https://example.com/intl/en-in/get-started?entry_point=home_page">Get started</a></section>'
                '<video src="clip.mp4" autoplay muted loop width="200" height="100"></video>'
                '<button type="button">Pause animation</button>'
                '<a href="https://video.example/1" aria-label="Play the film about the campus">'
                '<span style="font-size:0">Watch now</span></a>'
                '<div class="dark"><div class="white"><p style="color:#292a2e">Connect the work behind the work</p></div></div>'
                '<div style="filter:blur(0px)"><p style="color:#bbb">Faint words a no-op blur must not hide</p></div>'
                '<div><span class="hint">About</span><button aria-expanded="false" aria-controls="about-menu">'
                '<span style="position:absolute;width:1px;height:1px;overflow:hidden">About</span>▾</button>'
                '<ul id="about-menu" hidden><li><a href="/team">Team</a></li></ul></div>'
                '<p class="clamp">A long summary that the site deliberately shortens to two lines with an ellipsis at the end.</p>'
                '</main></div></body></html>')
        _, run = self.check(html)
        kinds = [finding["kind"] for finding in run["findings"]
                 if finding["kind"] in ("samelink", "labelname", "keyboard", "motion", "spacing", "contrast")]
        self.assertEqual(kinds, ["contrast"], run["findings"])
        self.assertIn("Faint words", str([f for f in run["findings"] if f["kind"] == "contrast"]))

    def test_a_video_with_no_way_to_pause_it_is_still_reported(self):
        html = ('<!doctype html><html lang="en"><head><title>Ride</title></head><body><main><h1>Ride</h1>'
                '<video src="clip.mp4" autoplay muted loop width="200" height="100"></video>'
                '<a href="/desktop">Desktop app</a></main></body></html>')
        _, run = self.check(html)
        self.assertIn("motion", [finding["kind"] for finding in run["findings"]], run["findings"])

    def test_focus_going_round_inside_a_frame_is_not_a_trap(self):
        from landmark import behaviour

        class Keys:
            def press(self, key):
                pass

        class Page:
            keyboard = Keys()

            def evaluate(self, script, *args):
                return None

        def stop(tag, index):
            return {"tag": tag, "tagIndex": index, "tabIndex": 0, "inDialog": False, "snippet": f"<{tag}>",
                    "inView": False, "covered": None, "box": [0, 0, 0, 0]}

        def run(frame_tag):
            order = iter([stop("a", n) for n in range(9)] + [stop(frame_tag, 99)] * 3)
            return behaviour._walk(Page(), lambda: next(order, None), looks=0)[1]

        self.assertIsNone(run("iframe"))
        self.assertIsNotNone(run("a"))

    def test_an_empty_onclick_on_a_container_is_not_a_mouse_only_control(self):
        # Landmark refuses pages with event handlers, so this runs the keyboard facts on a live page.
        from playwright.sync_api import sync_playwright
        from landmark import behaviour, browser

        with sync_playwright() as playwright:
            chromium = browser.launch(playwright)
            try:
                page = chromium.new_page()
                page.set_content('<main><div id="overlays" onclick=""><p>Hello</p></div>'
                                 '<div id="real" onclick="go()">Buy now</div></main>')
                facts = page.evaluate(behaviour._FACTS)
            finally:
                chromium.close()
        found = [item["snippet"] for item in facts["unreachable"]]
        self.assertFalse(any("overlays" in item for item in found), found)
        self.assertTrue(any("real" in item for item in found), found)

    def test_faint_text_hidden_from_screen_readers_still_needs_contrast(self):
        # aria-hidden hides text from screen readers, not from eyes. Text drawn in its own background
        # color is invisible, so it isn't hard to read.
        from landmark import browser

        audit = browser.inspect('<!DOCTYPE html><html lang="en"><title>Steps</title><main>'
                                '<ol aria-hidden="true"><li><span style="color:#f3441d;font-size:12px">01</span> Eval</li></ol>'
                                '<p aria-hidden="true" style="color:#fff;background:#fff">Invisible words</p></main></html>')["audit"]
        self.assertEqual([(item["text"], item["ratio"]) for item in audit["contrast"]], [("01", 3.71)])

    def test_a_second_link_to_the_same_product_can_skip_the_tab_order(self):
        # Shops repeat the product link on the price and keep only one in the Tab order, so keyboard
        # users don't hear every product three times. That's a recommended pattern, not a problem.
        from playwright.sync_api import sync_playwright
        from landmark import behaviour, browser

        with sync_playwright() as playwright:
            chromium = browser.launch(playwright)
            try:
                page = chromium.new_page()
                page.set_content('<main><a href="/p/1">Kettle</a>'
                                 '<a id="price" role="link" tabindex="-1" href="/p/1">$20</a>'
                                 '<a id="alone" role="link" tabindex="-1" href="/p/2">$30</a></main>')
                facts = page.evaluate(behaviour._FACTS)
            finally:
                chromium.close()
        found = [item["snippet"] for item in facts["unreachable"]]
        self.assertFalse(any("price" in item for item in found), found)
        self.assertTrue(any("alone" in item for item in found), found)

    def test_a_loading_placeholder_is_not_endless_motion(self):
        # In a copy with no scripts, the shimmering grey boxes a page shows while it loads never get
        # replaced. They hold nothing to read, so they aren't reported; a moving banner still is.
        from playwright.sync_api import sync_playwright
        from landmark import behaviour, browser

        spin = "@keyframes glow{from{opacity:1}to{opacity:.4}}"
        with sync_playwright() as playwright:
            chromium = browser.launch(playwright)
            try:
                page = chromium.new_page()
                page.set_content(f'<style>{spin}.moving{{animation:glow 1s infinite;width:300px;height:200px}}</style>'
                                 '<main><div class="moving SkeletonAnimation" id="skeleton"></div>'
                                 '<div class="moving" id="banner">Big sale today</div></main>')
                found = [item["snippet"] for item in page.evaluate(behaviour._MOTION)]
            finally:
                chromium.close()
        self.assertFalse(any("skeleton" in item for item in found), found)
        self.assertTrue(any("banner" in item for item in found), found)

    def test_small_crowded_icon_buttons_are_still_reported(self):
        html = ('<!doctype html><html lang="en"><head><title>Toolbar</title></head><body><main><h1>Toolbar</h1>'
                '<div><button aria-label="Bold" style="width:16px;height:16px;padding:0;margin:0">B</button>'
                '<button aria-label="Italic" style="width:16px;height:16px;padding:0;margin:0">I</button></div>'
                '</main></body></html>')
        _, run = self.check(html)
        self.assertIn("target", [finding["kind"] for finding in run["findings"]], run["findings"])

    def test_real_mismatches_are_still_reported(self):
        html = ('<!doctype html><html lang="en"><head><title>Shop</title></head><body><main><h1>Shop</h1>'
                '<a href="/a">More</a> <a href="/b">More</a>'
                '<button aria-label="Find products">Search</button></main></body></html>')
        _, run = self.check(html)
        kinds = sorted(finding["kind"] for finding in run["findings"] if finding["kind"] in ("samelink", "labelname"))
        self.assertEqual(kinds, ["labelname", "samelink", "samelink"])

    def test_the_main_heading_is_never_taken_from_a_menu(self):
        html = ('<!doctype html><html lang="en"><head><title>Garden tools</title></head><body>'
                '<nav><h2 style="font-size:40px">Skip to</h2><a href="#main">Main content</a></nav>'
                '<main id="main"><h2 style="font-size:24px">Garden tools</h2><p>Spades and forks.</p>'
                '<h3>Delivery</h3></main></body></html>')
        _, run = self.check(html)
        heading = next(finding for finding in run["findings"] if finding["kind"] == "heading")
        self.assertIn("Garden tools", heading["suggestion"]["summary"])
        self.assertNotIn("choose", heading["suggestion"])

    def test_names_from_inside_a_link_and_screen_reader_only_text_are_not_problems(self):
        html = ('<!doctype html><html lang="en"><head><title>Votes</title><style>'
                '.sr { text-indent: -5000px; overflow: hidden; width: 40px; color: #ccc; background: #fff; }'
                '</style></head><body><main><h1>Votes</h1>'
                '<a href="vote"><div title="upvote" style="width:10px;height:10px;background:#999"></div></a>'
                '<button class="sr" type="submit">Search</button></main></body></html>')
        _, run = self.check(html)
        self.assertEqual(run["status"], "clean", run["findings"])

    def test_whole_pages_are_accepted_and_checked(self):
        clean = ('<!doctype html><html lang="en"><head><title>Opening hours</title></head><body><main>'
                 '<h1>Opening hours</h1><p>We are open every day from 9 to 5.</p></main></body></html>')
        for name, expected in [("clean page", "clean"), ("aakanksha-portfolio.html", "blocked"), ("sports-shop.html", "blocked")]:
            with self.subTest(name=name):
                html = clean if expected == "clean" else (ROOT / "web/samples" / name).read_text(encoding="utf-8")
                workflow, run = self.check(html)
                self.assertEqual(run["status"], expected, [f["title"] for f in run.get("findings", [])])
                report = workflow.report(run["id"])
                self.assertIn("# Accessibility report:", report)
                self.assertIn("## What to fix" if expected == "blocked" else "**No problems found.**", report)

    def test_pages_with_safe_fixes_go_all_the_way_to_a_pull_request(self):
        for name, fixes in [("newsletter.html", 4)]:
            with self.subTest(name=name):
                workflow, run = self.check((ROOT / "web/samples" / name).read_text(encoding="utf-8"))
                self.assertEqual(run["status"], "proposed")
                self.assertEqual(sum("fix" in finding for finding in run["findings"]), fixes)
                verified = workflow.approve(run["id"], run["digest"])
                self.assertEqual(verified["status"], "verified", [c for c in verified["after"] if not c["passed"]])
                self.assertIn("## Still needs a person", workflow.pull_request(run["id"]))

    def test_accepted_suggestions_are_tried_approved_and_proven(self):
        workflow, run = self.check(SAMPLE)
        choices = {finding["key"]: finding["suggestion"]["value"] for finding in run["findings"]
                   if finding.get("suggestion", {}).get("value")}
        self.assertGreaterEqual(len(choices), 4)
        choices[next(finding["key"] for finding in run["findings"] if finding["kind"] == "image")] = "Riverside Library"
        proposed = workflow.apply_suggestions(run["id"], choices)
        self.assertEqual((proposed["status"], proposed["basedOn"]), ("proposed", run["id"]))
        self.assertIsNone(workflow.store.source(proposed["id"]))
        verified = workflow.approve(proposed["id"], proposed["digest"])
        self.assertEqual(verified["status"], "verified", [check for check in verified["after"] if not check["passed"]])
        self.assertIn('alt="Riverside Library"', workflow.get_source(proposed["id"]))
        self.assertEqual(verified["findingsAfter"], [])
        self.assertEqual(verified["axe"]["after"]["violations"], [])

    def test_a_certain_fix_the_person_unticks_is_left_out_and_the_rest_are_proven(self):
        workflow, run = self.check(SAMPLE)
        label = next(finding for finding in run["findings"] if finding["kind"] == "label" and "fix" in finding)
        kept = sum("fix" in finding for finding in run["findings"]) - 1
        proposed = workflow.apply_suggestions(run["id"], {}, [label["key"]])
        self.assertEqual((proposed["status"], proposed["basedOn"], proposed["skipped"]), ("proposed", run["id"], [label["key"]]))
        left = next(finding for finding in proposed["findings"] if finding["key"] == label["key"])
        self.assertTrue(left["skipped"])
        self.assertNotIn("fix", left)
        self.assertEqual(sum("fix" in finding for finding in proposed["findings"]), kept)
        # Ticking it again, before approving, brings the fix back.
        again = workflow.apply_suggestions(proposed["id"], {}, [])
        self.assertEqual(sum("fix" in finding for finding in again["findings"]), kept + 1)
        verified = workflow.approve(proposed["id"], proposed["digest"])
        self.assertEqual(verified["status"], "verified", [check for check in verified["after"] if not check["passed"]])
        self.assertNotIn('<label for="full-name">', workflow.get_source(proposed["id"]))
        self.assertIn("You left this fix out", workflow.pull_request(proposed["id"]))

    def test_only_a_certain_fix_can_be_left_out(self):
        workflow, run = self.check(SAMPLE)
        person = next(finding["key"] for finding in run["findings"] if "person" in finding)
        for skip in (["made-up"], [person], "label:0", [3]):
            with self.subTest(skip=skip), self.assertRaises(WorkflowError):
                workflow.apply_suggestions(run["id"], {}, skip)

    def test_values_that_were_never_offered_or_are_not_safe_are_refused(self):
        workflow, run = self.check(SAMPLE)
        lang = next(finding["key"] for finding in run["findings"] if finding["kind"] == "lang")
        for choices in ({}, {"made-up": "x"}, {lang: "not a language!"}, {lang: 3}):
            with self.subTest(choices=choices), self.assertRaises(WorkflowError):
                workflow.apply_suggestions(run["id"], choices)

    def test_a_color_the_stylesheet_insists_on_is_still_changed(self):
        html = ('<!doctype html><html lang="en"><head><title>T</title><style>p { color: #aaa !important }</style></head>'
                '<body><h1>T</h1><p>Faint words</p></body></html>')
        workflow, run = self.check(html)
        proposed = workflow.apply_suggestions(run["id"], {run["findings"][0]["key"]: "#555555"})
        self.assertEqual(workflow.approve(proposed["id"], proposed["digest"])["status"], "verified")

    def test_a_chosen_value_that_does_not_work_is_left_out(self):
        html = '<!doctype html><html lang="en"><head><title>T</title></head><body><h1>T</h1><p style="color:#aaa">Faint</p></body></html>'
        workflow, run = self.check(html)
        tried = workflow.apply_suggestions(run["id"], {run["findings"][0]["key"]: "#bbbbbb"})
        self.assertEqual(tried["status"], "blocked")
        self.assertIn("Landmark tried", tried["findings"][0]["person"])

    def test_pages_with_code_and_websites_are_reported_on_and_never_edited(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        site = {"url": "https://shop.example/", "title": "Shop", "html": SAMPLE}
        workflow = Workflow(RunStore(directory.name), load_cases(ROOT / "cases"), library=Library(directory.name),
                            fetch_page=lambda address: site)
        _, copied = workflow.check_page({"title": "Mine", "filename": "a.html", "html": SAMPLE + "<script>x()</script>"})
        case, fetched = workflow.check_url("https://shop.example/")
        self.assertEqual(case["savedFrom"], "https://shop.example/")
        for run in (copied, fetched):
            self.assertEqual((run["status"], run["diff"], run["digest"]), ("reported", None, None))
            self.assertIn("Recommended:", workflow.report(run["id"]))
            with self.assertRaises(WorkflowError):
                workflow.apply_suggestions(run["id"], {"lang": "en"})
            with self.assertRaises(WorkflowError):
                workflow.approve(run["id"], "a" * 64)

    def test_text_on_layers_it_cannot_measure_is_never_called_faint(self):
        # Each of these gave a false alarm on a real website: Stripe, Harvard and a Shopify theme.
        page = ('<!doctype html><html lang="en"><head><title>T</title><style>'
                '@keyframes fade {{ from {{ opacity: .2 }} to {{ opacity: 1 }} }} {}</style></head><body><h1>T</h1>{}</body></html>')
        for name, style, body in [
                ("waiting for a script", "p { opacity: .01 }", "<p>Words</p>"),
                ("blend mode", "p { color: #aaa; mix-blend-mode: hard-light }", "<p>Words</p>"),
                ("decorative layer", "div { position: relative; isolation: isolate; color: #fff } "
                 "div::before { content: ''; position: absolute; inset: 0; background: #000; z-index: -1 }", "<div>Words</div>")]:
            with self.subTest(name):
                _, run = self.check(page.format(style, body))
                self.assertEqual((run["status"], run["unsure"]["contrast"]), ("clean", 1))
        _, run = self.check(page.format("p { animation: fade 60s }", "<p>Words</p>"))
        self.assertEqual((run["status"], run["unsure"]["contrast"]), ("clean", 0))
        _, run = self.check(page.format("p { color: #aaa; animation: fade 60s }", "<p>Words</p>"))
        self.assertEqual([finding["kind"] for finding in run["findings"]], ["contrast"])

    def test_a_dropdown_button_is_not_named_by_its_current_choice(self):
        page = ('<!doctype html><html lang="en"><head><title>T</title></head><body><h1>T</h1>'
                '<button role="combobox">10</button><label for="b">Rows</label><button role="combobox" id="b">20</button>'
                '<button role="checkbox" aria-checked="false"></button></body></html>')
        _, run = self.check(page)
        self.assertEqual([finding["key"] for finding in run["findings"]], ["label:button:0", "label:button:2"])

    def test_colors_are_not_judged_without_the_page_s_stylesheets(self):
        html = ('<!doctype html><html lang="en"><head><title>T</title><link rel="stylesheet" href="a.css"></head>'
                '<body><h1>T</h1><p style="color:#aaa">Faint</p></body></html>')
        _, run = self.check(html)
        self.assertEqual((run["status"], run["stylesMissing"]), ("clean", True))

    def test_a_label_is_only_connected_to_the_field_written_right_after_it(self):
        html = ('<!doctype html><html lang="en"><head><title>Form</title></head><body><main><h1>Form</h1>'
                '<form><p><label>Name</label> <span>note</span> <input type="text" name="n"></form></main></body></html>')
        _, run = self.check(html)
        self.assertEqual(run["status"], "blocked")
        self.assertTrue(all("person" in finding for finding in run["findings"]))


if __name__ == "__main__":
    unittest.main()
