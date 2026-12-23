#!/usr/bin/env python3
"""Turn an exported WhatsApp chat into a summary of staff daily reports.

Everything runs on this computer. The script uses only the Python standard
library and never connects to the internet.
"""

import argparse
import csv
import re
import sys
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from pathlib import Path

# ---------------------------------------------------------------- reading chat

INVISIBLE = re.compile("[\u200e\u200f\u202a-\u202e\u2066-\u2069\ufeff]")
_DATE = r"(\d{1,4})[/.\-](\d{1,2})[/.\-](\d{1,4})\.?"
_TIME = r"(\d{1,2})[:.](\d{2})(?:[:.](\d{2}))?\s*([AaPp]\.?\s?[Mm]\.?)?"
ANDROID = re.compile(rf"^{_DATE},?\s+{_TIME}\s+[-\u2013]\s(.*)$")
IPHONE = re.compile(rf"^\[{_DATE},?\s+{_TIME}\]\s(.*)$")

EDITED = re.compile(r"\s*<This message was edited>\s*$", re.I)
DELETED = re.compile(
    r"^(this message was deleted|you deleted this message|null)\.?$", re.I)
MEDIA = re.compile(
    r"<media omitted>|<attached: [^>]*>|\S[^\n]*\(file attached\)"
    r"|\b(?:image|video|audio|sticker|gif|document|contact card) omitted\b", re.I)


class ReportError(Exception):
    """A problem the user can fix; shown without a traceback."""


@dataclass
class Message:
    when: datetime
    sender: str
    text: str
    media: bool = False


def read_chat(path):
    """Return the chat text from a .txt export, or from a .zip holding one."""
    path = Path(path)
    try:
        if path.suffix.lower() == ".zip":
            with zipfile.ZipFile(path) as archive:
                names = [n for n in archive.namelist()
                         if n.lower().endswith(".txt") and not n.startswith("__MACOSX")]
                chats = [n for n in names if Path(n).name == "_chat.txt"] or names
                if len(chats) != 1:
                    raise ReportError(
                        f"Expected one chat .txt file inside {path}, found {len(chats)}.")
                data = archive.read(chats[0])
        else:
            data = path.read_bytes()
        return data.decode("utf-8-sig")
    except (OSError, zipfile.BadZipFile) as error:
        raise ReportError(f"Could not read {path}: {error}") from error
    except UnicodeDecodeError as error:
        raise ReportError(
            f"{path} is not a plain text WhatsApp export (it is not UTF-8).") from error


def make_date(a, b, c, order):
    """Build a date from three number strings, or None if it is not a real date."""
    if len(a) == 4:
        year, month, day = a, b, c
    elif order == "dmy":
        day, month, year = a, b, c
    else:
        month, day, year = a, b, c
    year = int(year) + (2000 if len(year) <= 2 else 0)
    try:
        return date(year, int(month), int(day))
    except ValueError:
        return None


def make_time(hour, minute, second, ampm):
    hour = int(hour)
    if ampm:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if ampm[0] in "pP" else 0)
    try:
        return time(hour, int(minute), int(second or 0))
    except ValueError:
        return None


def match_header(line):
    """Return (date parts, time, rest of line, is_iphone) for a message's first line."""
    # Headers can contain direction marks and narrow no-break spaces. \s covers
    # the spaces; the marks are only stripped from the front so that the mark
    # iPhones put before system text survives in the rest of the line.
    line = re.sub(f"^{INVISIBLE.pattern}+", "", line)
    for pattern, iphone in ((IPHONE, True), (ANDROID, False)):
        found = pattern.match(line)
        if found:
            when = make_time(*found.groups()[3:7])
            if when is not None:
                return found.groups()[:3], when, found.group(8), iphone
    return None


def detect_date_order(headers):
    """Work out day/month order. Returns (order, True if it was only a guess)."""
    parts = [(p, t) for p, t in headers if len(p[0]) != 4]
    if not parts:
        return "dmy", False
    scores = {}
    for order in ("dmy", "mdy"):
        stamps = [(make_date(*p, order), t) for p, t in parts]
        invalid = sum(d is None for d, _ in stamps)
        real = [datetime.combine(d, t) for d, t in stamps if d]
        # Chats run forwards in time, so the wrong order tends to jump back.
        backwards = sum(b < a for a, b in zip(real, real[1:]))
        span = (max(real) - min(real)).days if real else 0
        scores[order] = (invalid, backwards, span)
    order = min(("dmy", "mdy"), key=scores.get)
    certain = scores["dmy"][:2] != scores["mdy"][:2]
    same = all(p[0] == p[1] for p, _ in parts)
    return order, not (certain or same)


def parse_chat(text, order="auto"):
    """Return (messages, date order used, whether that order was a guess)."""
    lines = [line.rstrip("\r") for line in text.split("\n")]
    headers = [match_header(line) for line in lines]
    guessed = False
    if order == "auto":
        order, guessed = detect_date_order([h[:2] for h in headers if h])

    raw = []  # [when, rest of first line and following lines, is_iphone]
    for line, header in zip(lines, headers):
        day = make_date(*header[0], order) if header else None
        if day:
            raw.append([datetime.combine(day, header[1]), [header[2]], header[3]])
        elif raw:
            raw[-1][1].append(line)

    messages = []
    for when, body, iphone in raw:
        sender, colon, first = body[0].partition(": ")
        if not colon:
            if not body[0].endswith(":"):
                continue  # system notice such as "Ravi joined"
            sender, first = body[0][:-1], ""
        content = "\n".join([first] + body[1:])
        marked = iphone and content.startswith("\u200e")
        content = EDITED.sub("", INVISIBLE.sub("", content)).strip()
        remaining, media = MEDIA.subn("", content)
        remaining = remaining.strip()
        if DELETED.match(remaining) or (marked and not media):
            continue  # deleted message, or an iPhone system notice
        messages.append(Message(when, clean_name(sender), remaining, bool(media)))
    if not messages:
        raise ReportError(
            "No WhatsApp messages found. Is this the .txt file from Export chat?")
    return messages, order, guessed


# ---------------------------------------------------------------------- staff


def clean_name(name):
    name = " ".join(INVISIBLE.sub("", name).split())
    return name.lstrip("~").strip()  # "~ Name" marks someone not in your contacts


def name_key(name):
    """Compare names ignoring case, and phone numbers ignoring punctuation."""
    name = clean_name(name)
    if re.fullmatch(r"\+?[\d\s().\-]{7,}", name):
        return re.sub(r"\D", "", name)
    return name.casefold()


def read_staff(path):
    """Read 'Name, other name, phone' lines. Returns (names, key -> name)."""
    try:
        text = Path(path).read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as error:
        raise ReportError(f"Could not read the staff list {path}: {error}") from error
    names, lookup = [], {}
    for row in csv.reader(text.splitlines(), skipinitialspace=True):
        cells = [clean_name(cell) for cell in row if clean_name(cell)]
        if not cells or cells[0].startswith("#"):
            continue
        if not names and cells[0].casefold() in ("name", "staff", "staff name"):
            continue  # spreadsheet heading
        name = cells[0]
        if name not in names:
            names.append(name)
        for cell in cells:
            if lookup.setdefault(name_key(cell), name) != name:
                raise ReportError(
                    f"The staff list uses '{cell}' for both "
                    f"{lookup[name_key(cell)]} and {name}.")
    if not names:
        raise ReportError(f"The staff list {path} has no names in it.")
    return names, lookup


# --------------------------------------------------------------- report format

FIELDS = {
    "name": r"name",
    "date": r"date",
    "done": r"(?:work\s+)?done(?:\s+today)?|today(?:'s\s+work)?",
    "issues": r"issues?(?:\s*(?:/|&|and|or)\s*blockers?)?|blockers?",
    "plan": r"plans?(?:\s+for\s+tomorrow)?|tomorrow(?:'s\s+plan)?",
}
FIELD_LINE = re.compile(
    r"^[\W_]*(?:\d+[.)]\s*)?[*_]*(?:"
    + "|".join(f"(?P<{key}>{words})" for key, words in FIELDS.items())
    + r")\s*[*_]*\s*(?::|=|\s[-\u2013])\s*[*_]*\s*(?P<value>.*)$", re.I)


def parse_fields(text):
    """Return the fields of a report in the suggested format, else None."""
    found, current = {}, None
    for line in text.replace("\u2019", "'").split("\n"):
        match = FIELD_LINE.match(line)
        if match:
            current = next(key for key in FIELDS if match.group(key))
            found.setdefault(current, []).append(match.group("value").strip())
        elif current:
            found[current].append(line.strip())
    if len(found) < 2 or not {"done", "issues", "plan"} & set(found):
        return None
    return {key: "\n".join(value).strip() for key, value in found.items()}


MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()


def parse_report_date(text, sent, order):
    """Read the Date field. Only the week up to the sent date is believable."""
    candidates = []
    numeric = re.search(r"(\d{1,4})[/.\-](\d{1,2})(?:[/.\-](\d{2,4}))?", text)
    if numeric:
        a, b, c = numeric.groups()
        for year in [c] if c else [str(sent.year), str(sent.year - 1)]:
            for each in (order, "mdy" if order == "dmy" else "dmy"):
                candidates.append(make_date(a, b, year, each))
    else:
        month = re.search(r"\b(" + "|".join(MONTHS) + r")[a-z]*", text, re.I)
        day = re.search(r"\b(\d{1,2})(?:st|nd|rd|th)?\b", text, re.I)
        year = re.search(r"\b(20\d\d)\b", text)
        if month and day:
            number = str(MONTHS.index(month.group(1).lower()) + 1)
            years = [year.group(1)] if year else [str(sent.year), str(sent.year - 1)]
            candidates = [make_date(day.group(1), number, y, "dmy") for y in years]
    for candidate in candidates:
        if candidate and timedelta(0) <= sent - candidate <= timedelta(days=7):
            return candidate
    return None


# ------------------------------------------------------------------ day by day


@dataclass
class Entry:
    day: date
    name: str
    status: str = "missed"  # "on time", "reported", "late", "missed" or "day off"
    sent: datetime = None
    late_by: timedelta = None
    in_format: bool = False
    text: str = ""
    fields: dict = field(default_factory=dict)
    notes: list = field(default_factory=list)


def build_entries(messages, names, lookup, days, *, order="dmy", deadline=None,
                  days_off=(), holidays=(), format_only=False, min_words=4):
    """Return one Entry per person per day."""
    formatted, free, notes = {}, {}, {}
    for message in messages:
        person = lookup.get(name_key(message.sender))
        day = message.when.date()
        fields = parse_fields(message.text)
        if fields is None:
            if not person:
                continue
            slot = (day, person)
            if message.media and not message.text:
                notes.setdefault(slot, []).append(
                    "sent a photo, voice note or file with no text")
            elif format_only or len(message.text.split()) < min_words:
                if message.text:
                    notes.setdefault(slot, []).append(
                        f'not counted: "{shorten(message.text)}"')
            else:
                free.setdefault(slot, []).append((message, {}))
            continue

        remarks = []
        named = lookup.get(name_key(fields.get("name", "")))
        if named and named != person:
            remarks.append(f"sent by {person or message.sender}")
            person = named
        if not person:
            continue
        if not any(fields.get(key) for key in ("done", "issues", "plan")):
            notes.setdefault((day, person), []).append("sent the report form left blank")
            continue
        if fields.get("date"):
            written = parse_report_date(fields["date"], day, order)
            if written is None:
                remarks.append(f'date "{shorten(fields["date"])}" not used')
            else:
                day = written
        formatted.setdefault((day, person), []).append((message, fields))
        notes.setdefault((day, person), []).extend(remarks)

    entries = []
    for day in days:
        for name in names:
            slot = (day, name)
            entry = Entry(day, name)
            found = formatted.get(slot) or free.get(slot)
            if found:
                entry.in_format = slot in formatted
                entry.sent = min(message.when for message, _ in found)
                entry.text = "\n\n".join(message.text for message, _ in found)
                for key in ("done", "issues", "plan"):
                    entry.fields[key] = "\n".join(
                        fields[key] for _, fields in found if fields.get(key))
                entry.status = "reported"
                if deadline:
                    due = datetime.combine(day, deadline)
                    # A report sent within the deadline minute is on time.
                    late = entry.sent.replace(second=0) - due
                    entry.status = "late" if late > timedelta(0) else "on time"
                    entry.late_by = late if late > timedelta(0) else None
            elif day.weekday() in days_off or day in holidays:
                entry.status = "day off"
            # Rejected messages only matter when nothing better was sent.
            entry.notes = [n for n in dict.fromkeys(notes.get(slot, []))
                           if not (found and n.startswith("not counted"))]
            entries.append(entry)
    return entries


# --------------------------------------------------------------------- output


def shorten(text, limit=60):
    text = " ".join(text.split())
    return text if len(text) <= limit else text[:limit - 3] + "..."


def show_day(day):
    return f"{day:%a} {day.day} {day:%b %Y}"


def show_sent(entry):
    """Time sent, with the date when it differs from the report's day."""
    clock = f"{entry.sent:%H:%M}"
    return clock if entry.sent.date() == entry.day else f"{show_day(entry.sent.date())} {clock}"


def show_gap(gap):
    minutes = int(gap.total_seconds() // 60)
    days, minutes = divmod(minutes, 1440)
    hours, minutes = divmod(minutes, 60)
    pieces = [f"{days} d" if days else "", f"{hours} h" if hours else "",
              f"{minutes} min" if minutes else ""]
    return " ".join(piece for piece in pieces if piece)


def make_summary(entries, names, warnings, deadline):
    days = sorted({entry.day for entry in entries})
    lines = ["STAFF REPORT SUMMARY", f"{show_day(days[0])} to {show_day(days[-1])}"]
    lines.append(f"Deadline: {deadline:%H:%M}" if deadline else "Deadline: none set")
    if warnings:
        lines += ["", "PLEASE CHECK"] + [f"- {warning}" for warning in warnings]

    lines += ["", "TOTALS"]
    for name in names:
        mine = [e.status for e in entries if e.name == name]
        reported = sum(s in ("on time", "late", "reported") for s in mine)
        line = f"- {name}: reported {reported}, missed {mine.count('missed')}"
        if deadline:
            line += f", late {mine.count('late')}"
        lines.append(line)

    lines += ["", "MISSED REPORTS"]
    missed = [e for e in entries if e.status == "missed"]
    for entry in missed:
        extra = f" ({'; '.join(entry.notes)})" if entry.notes else ""
        lines.append(f"- {show_day(entry.day)}: {entry.name}{extra}")
    if not missed:
        lines.append("None")

    if deadline:
        lines += ["", "LATE REPORTS"]
        late = [e for e in entries if e.status == "late"]
        for entry in late:
            lines.append(f"- {show_day(entry.day)}: {entry.name}, sent "
                         f"{show_sent(entry)} ({show_gap(entry.late_by)} late)")
        if not late:
            lines.append("None")

    lines += ["", "DAY BY DAY"]
    for day in days:
        lines += ["", f"=== {show_day(day)} ==="]
        for entry in (e for e in entries if e.day == day):
            heading = f"{entry.name}: {entry.status.upper()}"
            if entry.sent:
                heading += f", sent {show_sent(entry)}"
            if entry.notes:
                heading += f" ({'; '.join(entry.notes)})"
            lines.append(heading)
            lines += [f"    {line}" if line else "" for line in entry.text.split("\n")
                      if entry.text]
    return "\n".join(lines) + "\n"


def safe_cell(value):
    """Stop spreadsheets from running chat text such as '=1+1' as a formula."""
    value = str(value)
    return "'" + value if value[:1] in ("=", "+", "-", "@", "\t", "\r") else value


def write_csv(path, header, rows):
    # The BOM makes Excel show non-English text correctly.
    with open(path, "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows([safe_cell(cell) for cell in row] for row in rows)


def write_outputs(folder, summary, entries):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "summary.txt").write_text(summary, encoding="utf-8-sig")

    def common(entry):
        return [entry.day.isoformat(), entry.name, entry.status,
                f"{entry.sent:%Y-%m-%d %H:%M}" if entry.sent else "",
                int(entry.late_by.total_seconds() // 60) if entry.late_by else ""]

    header = ["Date", "Name", "Status", "Sent at", "Minutes late"]
    write_csv(
        folder / "reports.csv",
        header + ["Used report format", "Done today", "Issues / blockers",
                  "Plan for tomorrow", "Full text", "Notes"],
        [common(e) + [("yes" if e.in_format else "no") if e.sent else "",
                      e.fields.get("done", ""), e.fields.get("issues", ""),
                      e.fields.get("plan", ""), e.text, "; ".join(e.notes)]
         for e in entries])
    write_csv(folder / "missed_and_late.csv", header + ["Notes"],
              [common(e) + ["; ".join(e.notes)]
               for e in entries if e.status in ("missed", "late")])


# --------------------------------------------------------------- command line

WEEKDAYS = "mon tue wed thu fri sat sun".split()


def deadline_arg(text):
    match = re.fullmatch(_TIME, text.strip())
    value = make_time(*match.groups()) if match else None
    if value is None:
        raise argparse.ArgumentTypeError(f"'{text}' is not a time like 18:30 or 6:30pm")
    return value


def day_arg(text):
    try:
        return datetime.strptime(text.strip(), "%Y-%m-%d").date()
    except ValueError:
        raise argparse.ArgumentTypeError(
            f"'{text}' is not a date like 2026-12-22") from None


def days_arg(text):
    return [day_arg(part) for part in text.split(",") if part.strip()]


def weekdays_arg(text):
    result = set()
    for part in text.split(","):
        if part.strip()[:3].lower() not in WEEKDAYS:
            raise argparse.ArgumentTypeError(f"'{part}' is not a day like sun or sat,sun")
        result.add(WEEKDAYS.index(part.strip()[:3].lower()))
    return result


def build_parser():
    parser = argparse.ArgumentParser(
        description="Summarize staff daily reports from an exported WhatsApp chat. "
                    "Nothing leaves this computer.")
    parser.add_argument("chat", help="the exported .txt file, or the .zip from an iPhone")
    parser.add_argument("--staff", help="text file with one staff member per line")
    parser.add_argument("--deadline", type=deadline_arg, metavar="TIME",
                        help="daily deadline, such as 18:30 or 6:30pm")
    parser.add_argument("--from", dest="start", type=day_arg, metavar="YYYY-MM-DD",
                        help="first day to include (default: first day in the chat)")
    parser.add_argument("--to", dest="end", type=day_arg, metavar="YYYY-MM-DD",
                        help="last day to include (default: last day in the chat)")
    parser.add_argument("--days-off", type=weekdays_arg, default=set(), metavar="DAYS",
                        help="weekdays with no report expected, such as sun or sat,sun")
    parser.add_argument("--holidays", type=days_arg, default=[], metavar="DATES",
                        help="dates with no report expected, such as 2026-12-25,2027-01-01")
    parser.add_argument("--format-only", action="store_true",
                        help="count only messages that use the suggested report format")
    parser.add_argument("--min-words", type=int, default=4, metavar="N",
                        help="shortest ordinary message that counts as a report (default 4)")
    parser.add_argument("--date-order", choices=("auto", "dmy", "mdy"), default="auto",
                        help="day/month order in the chat file (default: work it out)")
    parser.add_argument("--out", default="reports-output", metavar="FOLDER",
                        help="where to save the results (default: reports-output)")
    return parser


def run(args):
    messages, order, guessed = parse_chat(read_chat(args.chat), args.date_order)
    first = min(m.when for m in messages).date()
    last = max(m.when for m in messages)
    start, end = args.start or first, args.end or last.date()
    if start > end:
        raise ReportError(f"The first day ({start}) is after the last day ({end}).")

    warnings = []
    if guessed:
        words = "day/month" if order == "dmy" else "month/day"
        warnings.append(f"Dates were read as {words}, but the chat does not make that "
                        "certain. If they look wrong, use --date-order dmy or mdy.")
    senders = {name_key(m.sender): m.sender for m in messages}
    if args.staff:
        names, lookup = read_staff(args.staff)
        for name in names:
            if not any(lookup.get(key) == name for key in senders):
                warnings.append(f"No messages from {name} anywhere in the chat. Check that "
                                "the staff list has the name exactly as WhatsApp shows it.")
        others = sorted(sender for key, sender in senders.items() if key not in lookup)
        if others:
            warnings.append("In the chat but not on the staff list: " + ", ".join(others))
    else:
        names, lookup = sorted(senders.values()), dict(senders)
        warnings.append("No staff list given, so everyone who wrote in the chat is "
                        "included and anyone who never wrote is not.")
    if end >= last.date():
        warnings.append(f"The last message in the chat is from {show_day(last.date())} "
                        f"{last:%H:%M}. Reports sent after the export are not included.")

    days = [start + timedelta(days=n) for n in range((end - start).days + 1)]
    entries = build_entries(
        messages, names, lookup, days, order=order, deadline=args.deadline,
        days_off=args.days_off, holidays=args.holidays,
        format_only=args.format_only, min_words=args.min_words)
    summary = make_summary(entries, names, warnings, args.deadline)
    write_outputs(args.out, summary, entries)
    return summary


def main(argv=None):
    args = build_parser().parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")  # older Windows consoles
    try:
        print(run(args))
        print(f"Saved summary.txt, reports.csv and missed_and_late.csv in {args.out}")
    except (ReportError, OSError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
