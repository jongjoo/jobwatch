import unittest

from slot_timing import measure


class SlotTimingTests(unittest.TestCase):
    def setUp(self):
        self.report = dict(mode="morning", slot_date="2026-12-19", run_id="10",
                           code_sha="abc", started_at="2026-12-19T07:54:00+09:00",
                           generated_at="2026-12-18T23:00:00Z", collection_status="partial",
                           list_sources_with_items=18)

    def check_slot(self, **options):
        return measure("2026-12-19", "morning", self.report,
                       observed_at="2026-12-19T09:00:00+09:00", **options)

    def test_deadline_inclusive_but_push_late(self):
        row = self.check_slot(run_id="10", nominal_at="2026-12-19T05:17:00+09:00",
                              created_at="2026-12-19T07:50:00+09:00",
                              runner_at="2026-12-19T07:53:30+09:00",
                              pushed_at="2026-12-19T08:00:02+09:00")
        self.assertTrue(row["generated_on_time"])
        self.assertFalse(row["pushed_on_time"])
        self.assertEqual(row["collection_status"], "partial")
        self.assertEqual([row[k] for k in ("nominal_to_created_s", "created_to_runner_s",
                                           "nominal_to_runner_s", "runner_to_collection_s",
                                           "collection_s", "generation_to_push_s")],
                         [9180, 210, 9390, 30, 360, 2])

    def test_no_guessed_times(self):
        self.report["generated_at"] = "2026-12-18T23:00:01Z"
        row = self.check_slot()
        self.assertEqual((row["status"], row["generation_late_s"]), ("late", 1))
        for key in ("nominal_to_created_s", "nominal_to_runner_s", "pushed_on_time"):
            self.assertIsNone(row[key])

    def test_stale_manual_and_other_slot_do_not_count(self):
        for mode, day in (("manual", None), ("evening", "2026-12-19"), ("morning", "2026-12-18")):
            self.report.update(mode=mode, slot_date=day)
            self.assertEqual(self.check_slot()["status"], "missing")
            self.assertIsNone(self.check_slot()["generated_on_time"])

    def test_missing_before_and_at_due(self):
        for hour, status in (("17:59:59", "pending"), ("18:00:00", "missing")):
            row = measure("2026-12-19", "evening", None,
                          observed_at=f"2026-12-19T{hour}+09:00")
            self.assertEqual(row["status"], status)

    def test_no_lists_is_not_a_usable_snapshot(self):
        self.report.update(collection_status="no_lists_collected", list_sources_with_items=0)
        self.assertEqual(self.check_slot()["status"], "no_lists")

    def test_reject_unbound_or_inconsistent_evidence(self):
        for options in (dict(run_id="9"), dict(runner_at="2026-12-19T07:53:30+09:00"),
                        dict(run_id="10", pushed_at="2026-12-18T22:59:59Z"),
                        dict(run_id="10", runner_at="2026-12-19T07:50:00")):
            with self.assertRaises(ValueError):
                self.check_slot(**options)
        self.report["started_at"] = "2026-12-19T05:16:59+09:00"
        with self.assertRaises(ValueError):
            self.check_slot()
