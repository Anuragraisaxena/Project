"""Tests use invented people only. Never add a real chat here."""

import contextlib
import csv
import io
import sys
import tempfile
import unittest
import zipfile
from datetime import date, datetime, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import whatsapp_reports as wr  # noqa: E402

SAMPLE = ROOT / "sample"
FORM = "Name: {}\nDate: {}\nDone today: {}\nIssues / blockers: None\nPlan for tomorrow: More"


def entries_for(chat, names=("Asha", "Bilal"), **options):
    messages, order, _ = wr.parse_chat(chat)
    days = sorted({m.when.date() for m in messages})
    lookup = {wr.name_key(n): n for n in names}
    found = wr.build_entries(messages, list(names), lookup, days, order=order, **options)
    return {(e.day.day, e.name): e for e in found}


class ParseChat(unittest.TestCase):
    def one(self, line):
        messages, _, _ = wr.parse_chat(line)
        self.assertEqual(len(messages), 1)
        return messages[0]

    def test_header_styles(self):
        expected = datetime(2026, 12, 22, 18, 5)
        for line in (
            "22/12/2026, 18:05 - Asha: hi",
            "22/12/26, 6:05 pm - Asha: hi",
            "12/22/26, 6:05\u202fPM - Asha: hi",
            "22.12.26, 18:05 - Asha: hi",
            "2026-12-22, 6:05 p.m. - Asha: hi",
            "[22/12/2026, 18:05:00] Asha: hi",
            "[12/22/26, 6:05:00\u202fPM] Asha: hi",
            "\u200e[22.12.26, 18:05:00] Asha: hi",
            "[2026/12/22 18:05:00] Asha: hi",
        ):
            with self.subTest(line=line):
                message = self.one(line)
                self.assertEqual((message.when, message.sender, message.text),
                                 (expected, "Asha", "hi"))

    def test_noon_and_midnight(self):
        self.assertEqual(self.one("22/12/26, 12:05 am - A: x").when.hour, 0)
        self.assertEqual(self.one("22/12/26, 12:05 pm - A: x").when.hour, 12)

    def test_multiline_blank_lines_and_crlf(self):
        message = self.one("22/12/2026, 18:05 - Asha: one\r\n\r\n10/20 done: yes\r\nthree")
        self.assertEqual(message.text, "one\n\n10/20 done: yes\nthree")

    def test_message_starting_on_second_line(self):
        self.assertEqual(self.one("22/12/2026, 18:05 - Asha:\nhello").text, "hello")

    def test_system_deleted_and_edited(self):
        messages, _, _ = wr.parse_chat(
            "22/12/2026, 18:00 - Asha joined using this group's invite link\n"
            "22/12/2026, 18:01 - Asha: This message was deleted\n"
            "22/12/2026, 18:02 - Asha: real text <This message was edited>\n"
            "[22/12/2026, 18:03:00] Asha: \u200eAsha added Bilal\n")
        self.assertEqual([m.text for m in messages], ["real text"])

    def test_media_caption_is_kept(self):
        message = self.one("22/12/2026, 18:05 - Asha: IMG-1.jpg (file attached)\nRoof is done")
        self.assertTrue(message.media)
        self.assertEqual(message.text, "Roof is done")

    def test_not_a_chat(self):
        with self.assertRaises(wr.ReportError):
            wr.parse_chat("just some notes")


class DateOrder(unittest.TestCase):
    def order(self, *dates):
        text = "\n".join(f"{d}, 18:00 - Asha: hi" for d in dates)
        return wr.parse_chat(text)[1:]

    def test_day_above_twelve(self):
        self.assertEqual(self.order("11/12/26", "13/12/26"), ("dmy", False))
        self.assertEqual(self.order("12/11/26", "12/13/26"), ("mdy", False))

    def test_order_from_time_running_forwards(self):
        self.assertEqual(self.order("11/30/26", "12/1/26")[0], "mdy")
        self.assertEqual(self.order("5/1/26", "3/2/26"), ("dmy", False))

    def test_ambiguous_is_reported_as_a_guess(self):
        self.assertEqual(self.order("1/12/26", "2/12/26", "3/12/26"), ("dmy", True))


class Fields(unittest.TestCase):
    def test_full_form_with_bold_and_multiline(self):
        fields = wr.parse_fields(
            "*Name:* Asha\n*Date:* 22/12\n*Done today:* a\nb\nBlockers: c\n4. Plan for tomorrow - d")
        self.assertEqual(fields, {"name": "Asha", "date": "22/12", "done": "a\nb",
                                  "issues": "c", "plan": "d"})

    def test_ordinary_text_is_not_a_form(self):
        self.assertIsNone(wr.parse_fields("Done today with the roof\nplanning to rest"))
        self.assertIsNone(wr.parse_fields("Name: Asha\nDate: 22/12"))

    def test_report_dates(self):
        sent = date(2026, 12, 22)
        for text in ("21/12/2026", "12/21/2026", "21-12", "21 Dec 2026", "Dec 21st", "2026-12-21"):
            with self.subTest(text=text):
                self.assertEqual(wr.parse_report_date(text, sent, "dmy"), date(2026, 12, 21))
        for text in ("23/12/2026", "21/12/2025", "today"):
            with self.subTest(text=text):
                self.assertIsNone(wr.parse_report_date(text, sent, "dmy"))
        self.assertEqual(wr.parse_report_date("31/12", date(2027, 1, 1), "dmy"),
                         date(2026, 12, 31))


class Entries(unittest.TestCase):
    def test_deadline_boundary(self):
        found = entries_for(
            "[22/12/2026, 18:30:59] Asha: roof work is finished today\n"
            "[22/12/2026, 18:31:00] Bilal: wiring work is finished today",
            deadline=time(18, 30))
        self.assertEqual(found[22, "Asha"].status, "on time")
        self.assertEqual(found[22, "Bilal"].status, "late")
        self.assertEqual(wr.show_gap(found[22, "Bilal"].late_by), "1 min")

    def test_no_deadline(self):
        found = entries_for("22/12/2026, 23:00 - Asha: roof work is finished today")
        self.assertEqual(found[22, "Asha"].status, "reported")
        self.assertEqual(found[22, "Bilal"].status, "missed")

    def test_form_beats_earlier_chatter(self):
        found = entries_for(
            "22/12/2026, 09:00 - Asha: reached the site and starting now\n"
            "22/12/2026, 19:00 - Asha: " + FORM.format("Asha", "22/12/2026", "Roof"),
            deadline=time(18, 30))
        self.assertEqual(found[22, "Asha"].status, "late")
        self.assertEqual(found[22, "Asha"].fields["done"], "Roof")

    def test_next_morning_report_counts_for_written_date(self):
        found = entries_for(
            "21/12/2026, 09:00 - Bilal: good morning\n"
            "22/12/2026, 08:00 - Asha: " + FORM.format("Asha", "21/12/2026", "Roof"),
            deadline=time(18, 30))
        self.assertEqual(found[21, "Asha"].status, "late")
        self.assertEqual(found[22, "Asha"].status, "missed")

    def test_report_sent_for_a_colleague(self):
        found = entries_for("22/12/2026, 18:00 - Asha: " + FORM.format("Bilal", "22/12", "Wiring"))
        self.assertEqual(found[22, "Bilal"].notes, ["sent by Asha"])
        self.assertEqual(found[22, "Asha"].status, "missed")

    def test_short_media_and_blank_form_do_not_count(self):
        found = entries_for(
            "21/12/2026, 18:00 - Asha: ok sir\n"
            "21/12/2026, 18:00 - Bilal: <Media omitted>\n"
            "22/12/2026, 18:00 - Asha: Done today:\nIssues / blockers:\nPlan for tomorrow:")
        self.assertTrue(all(e.status == "missed" for e in found.values()))
        self.assertIn("ok sir", found[21, "Asha"].notes[0])
        self.assertIn("voice note", found[21, "Bilal"].notes[0])
        self.assertIn("blank", found[22, "Asha"].notes[0])

    def test_format_only(self):
        found = entries_for("22/12/2026, 18:00 - Asha: roof work is finished today",
                            format_only=True)
        self.assertEqual(found[22, "Asha"].status, "missed")

    def test_days_off_and_holidays(self):
        chat = "20/12/2026, 18:00 - Asha: roof work is finished today\n21/12/2026, 18:00 - X: hi"
        found = entries_for(chat, days_off={6}, holidays=[date(2026, 12, 21)])
        self.assertEqual(found[20, "Asha"].status, "reported")
        self.assertEqual(found[20, "Bilal"].status, "day off")
        self.assertEqual(found[21, "Asha"].status, "day off")


class CommandLine(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def run_tool(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = wr.main([str(a) for a in args] + ["--out", str(self.folder / "out")])
        return code, out.getvalue(), err.getvalue()

    def rows(self, name):
        with open(self.folder / "out" / name, encoding="utf-8-sig", newline="") as handle:
            return list(csv.DictReader(handle))

    def test_android_sample(self):
        code, out, _ = self.run_tool(SAMPLE / "chat-android.txt", "--staff",
                                     SAMPLE / "staff.txt", "--deadline", "6:30pm")
        self.assertEqual(code, 0)
        self.assertIn("not on the staff list: Manager Test", out)
        statuses = [(r["Date"][-2:], r["Name"], r["Status"]) for r in self.rows("reports.csv")]
        self.assertEqual(statuses, [
            ("14", "Asha Example", "on time"), ("14", "Bilal Sample", "late"),
            ("14", "Chitra Demo", "late"), ("15", "Asha Example", "missed"),
            ("15", "Bilal Sample", "on time"), ("15", "Chitra Demo", "missed")])
        self.assertEqual(len(self.rows("missed_and_late.csv")), 4)

    def test_iphone_sample_as_zip(self):
        archive = self.folder / "chat.zip"
        with zipfile.ZipFile(archive, "w") as handle:
            handle.write(SAMPLE / "chat-iphone.txt", "_chat.txt")
        code, _, _ = self.run_tool(archive, "--staff", SAMPLE / "staff.txt", "--deadline", "18:30")
        self.assertEqual(code, 0)
        rows = self.rows("reports.csv")
        self.assertEqual([r["Status"] for r in rows], ["on time", "late", "missed"])
        self.assertEqual(rows[0]["Done today"], "Checked the store room\n\nCounted 40 boxes")

    def test_formulas_are_neutralised(self):
        chat = self.folder / "chat.txt"
        chat.write_text("22/12/2026, 18:00 - Asha: =SUM(1, 2, 3, 4)", encoding="utf-8")
        self.run_tool(chat)
        self.assertEqual(self.rows("reports.csv")[0]["Full text"], "'=SUM(1, 2, 3, 4)")

    def test_unknown_staff_name_and_phone_alias(self):
        chat, staff = self.folder / "chat.txt", self.folder / "staff.txt"
        chat.write_text("22/12/2026, 18:00 - +00 00000 00001: roof work is finished today",
                        encoding="utf-8")
        staff.write_text("Name\nAsha, +00 0000000001\nBilal\n", encoding="utf-8")
        _, out, _ = self.run_tool(chat, "--staff", staff)
        self.assertIn("No messages from Bilal", out)
        self.assertNotIn("No messages from Asha", out)

    def test_duplicate_alias_and_missing_file_are_plain_errors(self):
        staff = self.folder / "staff.txt"
        staff.write_text("Asha, Sam\nBilal, Sam\n", encoding="utf-8")
        for args in ((SAMPLE / "chat-android.txt", "--staff", staff), ("missing.txt",)):
            code, _, err = self.run_tool(*args)
            self.assertEqual(code, 1)
            self.assertTrue(err.startswith("Error: "))


if __name__ == "__main__":
    unittest.main()
