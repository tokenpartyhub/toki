"""Local reminder tests. No real user input, device, T3 call or T3 database."""

import json
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bridge"))
import hub
import pebble
import reminders

A, B, C = "a" * 24, "b" * 24, "c" * 24
WINDOW, WATCH = "1" * 24, "2" * 24


def card(phase="等你回答", request="choice", question="私密问题"):
    return SimpleNamespace(
        phase=phase,
        thread="private-thread",
        request=request,
        question=question,
        title="secret",
        options=("hello", "world"),
    )


class ReminderTests(unittest.TestCase):
    def setUp(self):
        self.q = reminders.Questions()

    def test_only_single_questions_and_no_content(self):
        self.assertEqual(
            reminders.request_keys(
                [
                    card("工作中"),
                    card("已完成"),
                    card("待处理"),
                    card("已中断"),
                    card(request=""),
                    card(question=""),
                ]
            ),
            [],
        )
        publisher = reminders.Publisher()
        with patch.object(reminders, "call", return_value={"state": "ok"}) as dispatch:
            self.assertEqual(publisher.update([card(), card()]), "ok")
        self.assertEqual(dispatch.call_args.args, ("questions",))
        fields = dispatch.call_args.kwargs
        self.assertEqual(set(fields), {"keys", "source"})
        self.assertEqual(len(fields["keys"]), 1)
        self.assertRegex(fields["keys"][0], r"^[0-9a-f]{24}$")
        self.assertNotIn("secret", str(fields))
        self.q.replace(**fields)
        self.assertEqual(set(self.q.heartbeat()), {"waiting", "alert"})
        with patch.object(reminders, "call", side_effect=ConnectionResetError()):
            self.assertEqual(publisher.update([card()]), "offline")

    def test_watch_withdraws_on_offline_and_exit(self):
        from unittest.mock import Mock

        project = Mock(spec=["cards"])
        project.cards.side_effect = [[card()], OSError(), [card()]]
        ui = SimpleNamespace(ERRORS=(OSError,))
        with (
            patch.object(reminders, "call", return_value={"state": "ok"}) as dispatch,
            patch.object(
                pebble.time, "sleep", side_effect=[None, None, KeyboardInterrupt()]
            ),
            patch("builtins.print"),
        ):
            pebble.watch(ui, project)
        self.assertEqual(
            [len(c.kwargs["keys"]) for c in dispatch.call_args_list], [1, 0, 1, 0]
        )
        self.assertTrue(all(c.args == ("questions",) for c in dispatch.call_args_list))

    def test_delayed_ack_and_same_count_replacement(self):
        self.q.replace(WINDOW, [A])
        first = self.q.heartbeat()
        self.assertNotEqual(first["alert"], 0)
        self.q.acknowledge(0)
        self.assertEqual(first, self.q.heartbeat())
        self.q.replace(WINDOW, [B])
        second = self.q.heartbeat()
        self.assertNotEqual(first["alert"], second["alert"])
        self.q.acknowledge(first["alert"])
        self.assertEqual(second, self.q.heartbeat())
        self.q.acknowledge(second["alert"])
        self.assertEqual(self.q.heartbeat(), {"waiting": 1, "alert": 0})
        self.q.replace(WINDOW, [])
        self.assertEqual(self.q.heartbeat(), {"waiting": 0, "alert": 0})
        self.q.replace(WINDOW, [B])
        self.assertEqual(self.q.heartbeat(), {"waiting": 1, "alert": 0})

    def test_coalesced_sources_expire_on_failure(self):
        with patch.object(reminders.time, "monotonic", return_value=10) as clock:
            self.q.replace(WINDOW, [A, B])
            self.q.replace(WATCH, [B, C])
            grouped = self.q.heartbeat()
            self.assertEqual(grouped["waiting"], 3)
            self.q.acknowledge(grouped["alert"])
            clock.return_value = 20
            self.q.replace(WATCH, [B])
            clock.return_value = 26
            self.assertEqual(self.q.heartbeat(), {"waiting": 1, "alert": 0})
            clock.return_value = 36
            self.assertEqual(self.q.heartbeat(), {"waiting": 0, "alert": 0})

    def test_resolved_before_device_available(self):
        self.q.replace(WINDOW, [A])
        self.q.acknowledge(self.q.heartbeat()["alert"])
        self.q.replace(WINDOW, [A, B])
        self.assertNotEqual(self.q.heartbeat()["alert"], 0)
        self.q.replace(WINDOW, [A])
        self.assertEqual(self.q.heartbeat(), {"waiting": 1, "alert": 0})

    def test_hub_compatibility_and_receipt(self):
        instance = hub.Hub()

        def report(keys):
            return instance.call({"op": "questions", "source": WINDOW, "keys": keys})[
                "state"
            ]

        self.assertEqual(report([A]), "offline")
        dev = instance.usb = hub.Device(None, "USB", instance.questions)
        base = {"device": "TOKI-S3", "event": "status"}
        dev.handle(base, b"")
        self.assertEqual(report([A]), "upgrade")
        pulse = instance.questions.heartbeat()["alert"]
        dev.handle({**base, "alert_shown": pulse}, b"")
        self.assertEqual(report([A]), "ok")
        self.assertEqual(instance.questions.heartbeat(), {"waiting": 1, "alert": 0})
        for keys in ["bad", [None], ["private text"], [B] * 101]:
            with self.assertRaises(ValueError):
                report(keys)
        self.assertEqual(report([]), "ok")
        self.assertEqual(instance.questions.heartbeat(), {"waiting": 0, "alert": 0})


@unittest.skipUnless(os.getenv("TOKI_TEST_PEBBLE"), "supply a trusted Pebble checkout")
class PanelReminderTests(unittest.TestCase):
    def test_panel_with_real_pending_filter(self):
        ui = pebble.load_ui(Path(os.environ["TOKI_TEST_PEBBLE"]))
        with tempfile.TemporaryDirectory() as folder:
            db = Path(folder) / "test.sqlite"
            con = sqlite3.connect(db)
            self.addCleanup(con.close)
            con.executescript("""
            CREATE TABLE orchestration_v2_projection_runtime_requests
            (runtime_request_id,thread_id,status,resolved_at,kind);
            CREATE TABLE orchestration_v2_projection_turn_items(thread_id,type,payload_json);
            INSERT INTO orchestration_v2_projection_runtime_requests
            VALUES('req','t','pending',NULL,'user_input');
            """)
            con.execute(
                "INSERT INTO orchestration_v2_projection_turn_items VALUES(?,?,?)",
                (
                    "t",
                    "user_input_request",
                    json.dumps(
                        {"requestId": "req", "questions": [{"question": "private"}]}
                    ),
                ),
            )
            con.commit()
            project = ui.Project(folder, write=False, db=db)
            panel = pebble.build_panel(ui, project, Path(folder), notify=True)
            rows = [
                {
                    "threadId": "t",
                    "status": "running",
                    "latestRunId": "run",
                    "title": "private",
                }
            ]
            q = reminders.Questions()

            def local(op, **fields):
                self.assertEqual(op, "questions")
                q.replace(**fields)
                return {"state": "ok"}

            with (
                patch("companion.cli", return_value=rows) as cli,
                patch.object(reminders, "call", local),
            ):
                panel.refresh()
                self.assertFalse(panel.bell)
                self.assertEqual(q.heartbeat()["waiting"], 1)
                panel.draw()
                panel.tap(220, 100)
                self.assertFalse(panel.notify)
                self.assertEqual(q.heartbeat()["waiting"], 0)
                panel.draw()
                panel.tap(220, 100)
                self.assertTrue(panel.notify)
                self.assertEqual(q.heartbeat()["waiting"], 1)
                con.execute(
                    "UPDATE orchestration_v2_projection_runtime_requests SET kind='approval'"
                )
                con.commit()
                panel.refresh()
                self.assertEqual(q.heartbeat()["waiting"], 0)
                cli.side_effect = ui.Unavailable()
                panel.refresh()
                self.assertFalse(panel.active)
                self.assertEqual(q.heartbeat()["waiting"], 0)
                self.assertTrue(
                    all(
                        c.args == ("list", "--project", project.path)
                        for c in cli.call_args_list
                    )
                )
