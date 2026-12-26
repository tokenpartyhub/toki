"""Local fixture tests. Optional panel tests run against a supplied Pebble checkout."""

import json
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bridge"))
import pebble


class InboxTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.inbox = Path(tmp.name)

    def add(self, sequence=1, **fields):
        key = f"20261226-1510{sequence:02d}-abcd0123"
        folder = self.inbox / key
        folder.mkdir()
        data = {
            "id": key,
            "origin": "device",
            "text": "结算页请显示优惠金额",
            "ocr": "图片里的文字",
            "reply": "助手的回答",
        }
        data.update(fields)
        (folder / "item.json").write_text(json.dumps(data))
        return folder

    def test_import_boundary(self):
        self.add(text="  明天  给\n 我看样机  ")
        self.add(2, origin="agent")
        self.add(3, id="mismatch")
        self.add(4, text="   ")
        self.add(5, text="\u202e反向文字")
        self.add(6, text="字" * 500)
        self.add(7, text=["invalid"])
        (self.add(8) / "item.json").write_text("{")
        (self.add(9) / "item.json").write_text("[]")
        folder = self.add(10)
        (folder / "item.json").write_text(
            json.dumps({"id": folder.name, "origin": "device", "text": "未就绪"})
        )
        (self.inbox / "20261226-151011-abcd0123").symlink_to(folder)
        notes = pebble.recent(self.inbox)
        self.assertEqual(notes, [pebble.Note("12/26  15:10:01", "明天 给 我看样机")])
        self.assertNotIn("助手的回答", notes[0].draft())
        self.assertNotIn("图片里的文字", notes[0].draft())
        self.assertEqual(pebble.recent(self.inbox / "none"), [])

    def test_last_four(self):
        for i in range(7):
            self.add(i, text=str(i))
        self.assertEqual([n.text for n in pebble.recent(self.inbox)], list("6543"))


@unittest.skipUnless(
    os.getenv("TOKI_TEST_PEBBLE"), "set TOKI_TEST_PEBBLE to a trusted checkout"
)
class PanelTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.inbox = Path(tmp.name)
        ui = pebble.load_ui(Path(os.environ["TOKI_TEST_PEBBLE"]))
        self.project = ui.Project(self.inbox, write=True)
        self.panel = pebble.build_panel(ui, self.project, self.inbox)
        mock = patch(
            "companion.cli", side_effect=AssertionError("Unexpected T3 operation")
        )
        self.cli = mock.start()
        self.addCleanup(mock.stop)

    def tap(self, x, y):
        self.assertEqual(self.panel.draw().size, (480, 800))
        self.panel.tap(x, y)

    def test_import_confirmation_and_delivery(self):
        self.tap(270, 740)
        self.tap(300, 90)
        self.assertEqual(self.panel.page, "toki")
        self.assertEqual(self.panel.notes, [])
        InboxTests.add(self, text="请核对结算结果" * 43)
        self.tap(300, 740)  # reload
        self.tap(230, 210)
        p = self.panel
        self.assertEqual(p.page, "edit")
        self.assertIsNone(p.card)
        self.assertIn("请核对结算结果", p.draft)
        self.assertNotIn("图片里的文字", p.draft)
        p.key("。")
        expected = p.draft
        self.tap(300, 740)  # review
        self.tap(300, 740)  # not the final page
        self.assertEqual(p.page, "confirm")
        self.cli.assert_not_called()
        for _ in range(6):
            self.tap(375, 565)
        self.cli.side_effect = None
        self.cli.return_value = {"threadId": "test-only"}
        self.tap(300, 740)
        self.assertEqual(p.page, "note")
        self.cli.assert_called_once_with(
            "start", self.project.path, "-", message=expected
        )

    def test_existing_work_and_read_only(self):
        p = self.panel
        with patch.object(
            pebble, "recent", side_effect=AssertionError("should not read inbox")
        ):
            self.project.write = False
            self.tap(300, 740)
            self.assertEqual(p.page, "home")
            self.project.write = True
            p.edit("保留草稿", new=True)
            self.tap(300, 90)
            self.assertEqual(p.draft, "保留草稿")
            p.card = object()
            p.edit()
            self.tap(300, 90)
            self.assertEqual(p.page, "edit")
        self.cli.assert_not_called()
