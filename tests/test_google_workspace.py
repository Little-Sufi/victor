import os
import unittest
from pathlib import Path
from core.google_workspace import GoogleWorkspaceEngine


class TestGoogleWorkspaceEngine(unittest.TestCase):
    def setUp(self):
        self.engine = GoogleWorkspaceEngine()

    def test_status_reporting(self):
        status = self.engine.get_status()
        self.assertIn("status", status)
        self.assertIn("services", status)
        self.assertIn("google_drive", status["services"])
        self.assertIn("google_calendar", status["services"])
        self.assertIn("google_docs", status["services"])
        self.assertIn("google_sheets", status["services"])
        self.assertIn("vault", status)

    def test_docs_and_drive_workflow(self):
        # 1. Create a doc
        doc_res = self.engine.docs_create_or_append("Strategic_Plan_2027", "Autonomous system orchestration initialized.")
        self.assertEqual(doc_res["status"], "success")
        self.assertTrue(os.path.isfile(doc_res["path"]))

        # 2. Search Drive / Vault for it
        search_res = self.engine.drive_search("Strategic_Plan_2027")
        self.assertEqual(search_res["status"], "success")
        matching = [f for f in search_res["files"] if "Strategic_Plan_2027" in f["name"]]
        self.assertTrue(len(matching) >= 1)

        # 3. Read it back
        read_res = self.engine.drive_read("Strategic_Plan_2027")
        self.assertEqual(read_res["status"], "success")
        self.assertIn("Autonomous system orchestration", read_res["content"])

    def test_sheets_append(self):
        sheet_res = self.engine.sheets_append_row("Revenue_Tracker", ["2026-11-15", "$420.00", "Stripe Recovery", "Active"])
        self.assertEqual(sheet_res["status"], "success")
        self.assertTrue(os.path.isfile(sheet_res["path"]))

    def test_calendar_event_scheduling(self):
        cal_res = self.engine.calendar_create_event(
            summary="Executive Review with Sir",
            start_time="2026-11-16T10:00:00Z",
            end_time="2026-11-16T11:00:00Z",
            description="Autonomous system review and API integration alignment."
        )
        self.assertIn(cal_res["status"], ("success", "staged_in_vault"))
        events_res = self.engine.calendar_list_events(days_ahead=7)
        self.assertEqual(events_res["status"], "success")
        self.assertTrue(any(e.get("summary") == "Executive Review with Sir" for e in events_res["events"]))
