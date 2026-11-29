import json
import re
from hashlib import sha256
from pathlib import Path
import unittest
from unittest.mock import patch

from PIL import Image
import streamlit as st
from streamlit.testing.v1 import AppTest

from thalab.rbc_atlas import ENTRIES


ROOT = Path(__file__).resolve().parents[1]
ATLAS_PAGE = "pages/4_RBC_Atlas.py"


class AtlasTests(unittest.TestCase):
    def test_home_and_atlas_use_app_relative_streamlit_media(self):
        app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=20).run()
        home = "".join(element.proto.body for element in app.get("html"))
        self.assertRegex(home, r'--module-art: url\("mock/media/[^"]+\.png"\)')

        app.switch_page(ATLAS_PAGE).run()
        card = app.button(key="atlas_pick_target-cell")
        thumbnail = re.match(r"!\[\]\((mock/media/[^)]+\.webp)\)", card.label)
        self.assertIsNotNone(thumbnail)
        detail = next(element.proto.body for element in app.get("html") if 'class="atlas-enlarge"' in element.proto.body)
        self.assertIn(f'href="{thumbnail[1]}"', detail)
        self.assertIn(f'<img src="{thumbnail[1]}"', detail)

    def test_microcyte_download_separates_observations_and_educational_tips(self):
        app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=20).run()
        app.switch_page(ATLAS_PAGE).run()
        app.button(key="atlas_pick_microcyte").click().run()
        with patch.object(st, "download_button", wraps=st.download_button) as download:
            app.segmented_control(key="atlas_mode").set_value("AI Reference Atlas").run()
        self.assertFalse(app.exception)
        payload = next(call.args[1] for call in download.call_args_list
                       if call.kwargs.get("file_name") == "microcyte.json")
        metadata = json.loads(payload)
        microcyte = next(entry for entry in ENTRIES if entry.slug == "microcyte")
        self.assertEqual(metadata["visible_features"], list(microcyte.visible_features))
        self.assertNotIn("ลิมโฟไซต์", metadata["description"] + " ".join(metadata["visible_features"]))
        self.assertIn("ลิมโฟไซต์", " ".join(metadata["educational_guidance"]["identification_tips"]))

    def test_all_entries_have_distinct_readable_local_illustrations(self):
        illustrations = set()
        for entry in ENTRIES:
            with self.subTest(slug=entry.slug):
                path = ROOT / "static" / "rbc-atlas" / f"{entry.slug}.webp"
                self.assertTrue(entry.visible_features)
                self.assertNotEqual(entry.visible_features, entry.features)
                with Image.open(path) as image:
                    image.load()
                    self.assertEqual(image.format, "WEBP")
                    digest = sha256(image.tobytes()).digest()
                    self.assertNotIn(digest, illustrations)
                    illustrations.add(digest)

    def test_navigation_and_browsing_on_the_actual_page(self):
        app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=20).run()
        menus = [link.label for link in app.sidebar.get("page_link")]
        index = menus.index("RBC Analysis")
        self.assertEqual(menus[index + 1:index + 3], ["RBC Morphology Atlas", "เกี่ยวกับโครงการ"])
        app.switch_page("pages/5_About_ThalLink.py").run()
        self.assertFalse(app.exception)
        app.switch_page(ATLAS_PAGE).run()
        self.assertFalse(app.exception)
        self.assertEqual(app.session_state["atlas_selected"], "target-cell")

        app.button(key="atlas_pick_microcyte").click().run()
        self.assertEqual(app.session_state["atlas_selected"], "microcyte")
        app.button(key="atlas_next").click().run()
        visible_cards = [button.key for button in app.button if button.key and button.key.startswith("atlas_pick_")]
        self.assertNotIn("atlas_pick_microcyte", visible_cards)
        self.assertIn("atlas_pick_" + app.session_state["atlas_selected"], visible_cards)

        app.pills(key="atlas_category").set_value("Distribution").run()
        entry = next(entry for entry in ENTRIES if entry.slug == "rouleaux")
        app.text_input(key="atlas_search").set_value(entry.thai).run()
        self.assertEqual(app.session_state["atlas_selected"], entry.slug)
        self.assertEqual([button.key for button in app.button if button.key and button.key.startswith("atlas_pick_")],
                         ["atlas_pick_rouleaux"])
        app.segmented_control(key="atlas_mode").set_value("AI Reference Atlas").run()
        self.assertFalse(app.exception)
        downloads = app.get("download_button")
        self.assertEqual(len(downloads), 2)
        self.assertTrue(all(button.proto.url for button in downloads))

        app.text_input(key="atlas_search").set_value("no-such-thallink-entry").run()
        self.assertFalse(app.exception)
        self.assertFalse(any(button.key and button.key.startswith("atlas_pick_") for button in app.button))
        self.assertFalse(app.get("download_button"))
        app.text_input(key="atlas_search").set_value("").run()
        self.assertFalse(app.exception)
        self.assertIn(app.session_state["atlas_selected"], {e.slug for e in ENTRIES if e.category == "Distribution"})
