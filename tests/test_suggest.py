import unittest

from landmark import scan, suggest
from landmark.rules import RULES

from test_scan import state


def item(tag="a", index=0, attrs=None, **extra):
    return {"index": index, "tag": tag, "tagIndex": index, "attrs": attrs or {}, "snippet": f"<{tag}>", **extra}


class DraftTests(unittest.TestCase):
    def test_names_come_from_evidence_on_the_page(self):
        cases = [
            (suggest.button(item("button", hints=[["class", "btn"], ["class", "fa fa-trash"]])), "Delete"),
            (suggest.button(item("button", hints=[["tooltip", "Save draft"], ["class", "icon-trash"]])), "Save draft"),
            (suggest.link(item(attrs={"href": "https://www.instagram.com/x"}, hints=[])), "Instagram"),
            (suggest.link(item(attrs={"href": "mailto:hi@example.com"}, hints=[])), "Email hi@example.com"),
            (suggest.link(item(attrs={"href": "/opening-hours.html"}, hints=[])), "Opening hours"),
            (suggest.link(item(attrs={"href": "#search"}, hints=[])), "Search"),
            (suggest.image(item("img", attrs={"src": "/a/red-bicycle_800x600.jpg"})), "Red bicycle"),
            (suggest.image(item("img", attrs={"src": "x.png"}, caption="The team in 2024")), "The team in 2024"),
            (suggest.label({"type": "text", "name": "postal_code"}), "Postal code"),
        ]
        for suggestion, expected in cases:
            with self.subTest(expected=expected):
                self.assertEqual(suggestion["value"], expected)
                self.assertTrue(suggestion["basis"])

    def test_it_says_so_when_there_is_no_evidence(self):
        for suggestion in (suggest.button(item("button", hints=[["class", "btn chevron-left"]])),
                           suggest.image(item("img", attrs={"src": "IMG_20240102.jpg"})),
                           suggest.image(item("img", attrs={"src": "/9f8e7d6c5b4a.png"})),
                           suggest.link(item(attrs={"href": "/p/12345"}, hints=[])),
                           suggest.language({"sampleText": "OK 123"})):
            self.assertEqual(suggestion["value"], "")
            self.assertTrue(suggestion["needsInput"])

    def test_weak_or_machine_names_are_not_offered_as_ready(self):
        # All of these were offered as ready on real Shopify stores.
        for suggestion in (suggest.label({"type": "checkbox", "name": "filter.v.m.custom.color_swatch"}),
                           suggest.link(item(attrs={"href": "/collections/all?filter.p.product_type=Fries"}, hints=[])),
                           suggest.image(item("img", attrs={"src": "/assets/6192735812367587-top.webp?v=4"}))):
            self.assertTrue(suggestion["needsInput"], suggestion)
        for suggestion in (suggest.image(item("img", attrs={"src": "/a/red-bicycle.jpg"})),
                           suggest.label({"type": "text", "name": "postal_code"})):
            self.assertTrue(suggestion["check"])
        # "font-medium" is a text weight, not the Medium logo.
        self.assertTrue(suggest.button(item("button", hints=[["class", "btn font-medium"]]))["needsInput"])
        self.assertEqual(suggest.link(item(attrs={"href": "/products/mystery-box-2027"}, hints=[]))["value"], "Mystery box 2027")
        self.assertEqual(suggest.button(item("button", hints=[["class", "btn product-card-wishlist-btn"]]))["value"], "Wishlist")

    def test_an_image_beside_the_same_words_is_offered_as_decoration(self):
        suggestion = suggest.image(item("img", attrs={"src": "cart.png"}, controlText="View cart"))
        self.assertEqual((suggestion["value"], suggestion["decorative"]), ("", True))

    def test_languages_by_words_and_by_script(self):
        self.assertEqual(suggest.language({"sampleText": "The fees and charges for this account are on the next page"})["value"], "en")
        self.assertEqual(suggest.language({"sampleText": "खाता खोलने के लिए यहाँ क्लिक करें"})["value"], "hi")
        self.assertEqual(suggest.language({"sampleText": "x", "locale": "pt_BR"})["value"], "pt-BR")

    def test_suggested_colors_pass_and_stay_on_the_same_side(self):
        for color, background in [((170, 170, 170), (255, 255, 255)), ((56, 126, 209), (255, 255, 255)), ((90, 90, 90), (20, 20, 20))]:
            better = suggest.passing_color(color, background, 4.5)
            self.assertGreaterEqual(suggest.ratio(better, background), 4.5)
            self.assertEqual(sum(color) > sum(background), sum(better) > sum(background))

    def test_white_text_keeps_its_color_and_the_background_moves(self):
        found = {"color": [255, 255, 255], "background": [56, 126, 209], "needed": 4.5, "ownBackground": True}
        suggestion = suggest.contrast(found)
        self.assertEqual(suggestion["attribute"], "background-color")
        self.assertTrue(suggestion["canApply"])
        self.assertFalse(suggest.contrast({**found, "ownBackground": False})["canApply"])

    def test_a_person_s_value_is_checked_before_it_reaches_the_page(self):
        color = {"attribute": "color", "canApply": True}
        self.assertEqual(suggest.clean_choice(color, "#123abc"), "#123abc")
        for bad in ("red; background: url(x)", "", "#12", None):
            self.assertIsNone(suggest.clean_choice(color, bad))
        self.assertIsNone(suggest.clean_choice({"attribute": "lang", "canApply": True}, 'en" onload="x'))
        self.assertIsNone(suggest.clean_choice({"attribute": "alt", "canApply": False}, "A cat"))


    def test_hint_text_becomes_a_short_name(self):
        for hint, name in (("Enter your email here", "Email"), ("Type your message…", "Message"),
                           ("Please enter a valid phone number", "Phone number"), ("Company", "Company")):
            self.assertEqual(suggest.label({"placeholder": hint})["value"], name)

    def test_label_in_name_keeps_the_action(self):
        value = suggest.label_in_name({"seen": "1:05 Why agents send small jobs to big models",
                                       "name": "Play the launch video"})["value"]
        self.assertIn("1:05 Why agents", value)
        self.assertIn("Play the launch video", value)
        self.assertEqual(suggest.label_in_name({"seen": "Buy", "name": "Buy now"})["value"], "Buy now")


class AcceptTests(unittest.TestCase):
    SOURCE = '<html><head></head><body><img src="a.png"><button class="x"></button></body></html>'

    def found(self, **audit):
        return {**state([], counts={"img": 1, "button": 1}, title="", headings=[],
                        images=[item("img", attrs={"src": "a.png"})],
                        buttons=[item("button", attrs={"class": "x"}, hints=[])], **audit), "name": {"buttons": 1, "unnamed": 1}}

    def test_nothing_is_edited_until_a_suggestion_is_accepted(self):
        findings, patched, _ = scan.plan(self.SOURCE, self.found(), ["name"])
        self.assertIsNone(patched)
        self.assertEqual({finding["kind"] for finding in findings}, {"image", "button", "title"})

    def test_accepted_values_are_escaped_and_written_to_the_right_elements(self):
        _, patched, details = scan.plan(self.SOURCE, self.found(), ["name"], {
            "image:0": 'A "big" <dog>', "button:button:0": "Close", "title": "Fees & charges"})
        self.assertIn('alt="A &quot;big&quot; &lt;dog&gt;"', patched)
        self.assertIn('<button class="x" aria-label="Close">', patched)
        self.assertIn("<head><title>Fees &amp; charges</title></head>", patched)
        self.assertEqual(len(details["applied"]), 3)

    def test_a_mismatch_between_browser_and_source_is_never_edited(self):
        for source in (self.SOURCE.replace("a.png", "b.png"), self.SOURCE.replace("<img", '<img src="a.png"><img', 1)):
            findings, patched, _ = scan.plan(source, self.found(), [], {"image:0": "A dog"})
            self.assertIsNone(patched)
            self.assertFalse(next(finding for finding in findings if finding["key"] == "image:0")["suggestion"]["canApply"])

    def test_every_kind_of_finding_has_a_published_rule(self):
        self.assertEqual(set(scan._ORDER), set(RULES))


if __name__ == "__main__":
    unittest.main()
