# WhatsApp staff report summary

This tool reads a WhatsApp chat you have exported and tells you, for each person
and each day, whether they reported, when, and what they wrote. It also lists
missed and late reports.

It runs on your own computer and never sends the chat anywhere.

## 1. Export the chat from your phone

**Android:** open the chat or group, tap the three dots, then **More**, then
**Export chat**, then **Without media**.

**iPhone:** open the chat or group, tap its name at the top, scroll down, tap
**Export chat**, then **Without media**.

Send the file to your computer, for example by email to yourself. You will get a
`.txt` file, or a `.zip` file. Both work, and you do not need to unzip it. The menu
names can differ a little between WhatsApp versions.

## 2. Get ready

1. Install Python 3.9 or newer from <https://www.python.org/downloads/>. On
   Windows, tick "Add Python to PATH" if the installer offers it.
2. On GitHub, click **Code**, then **Download ZIP**, and unzip it.
3. Put your exported chat in this `whatsapp-reports` folder and rename it to
   `chat.txt` (or `chat.zip`).
4. In the same folder, make a text file called `staff.txt` with one person per line:

   ```
   Asha Example, Asha Site Office
   Bilal Sample, +00 00000 00001
   Chitra Demo
   ```

   Start with the name you want in the summary. After a comma, add any other name or
   number WhatsApp shows for that person. The exported file uses the names saved in
   **your** phone's contacts, and phone numbers for people you have not saved.

## 3. Run it

Open a terminal in the `whatsapp-reports` folder. On Windows, open the folder, type
`cmd` in the address bar and press Enter. Then run:

```
python whatsapp_reports.py chat.txt --staff staff.txt --deadline 18:30 --days-off sun
```

On a Mac, type `python3` instead of `python`.

To try it with invented data first:

```
python whatsapp_reports.py sample/chat-android.txt --staff sample/staff.txt --deadline 18:30
```

## 4. Read the results

The summary appears on screen. Three files are saved in `reports-output`, replacing
those from the previous run:

| File | What is in it |
| --- | --- |
| `summary.txt` | The readable summary |
| `reports.csv` | One row per person per day, with the full text. Opens in Excel or Google Sheets |
| `missed_and_late.csv` | Only the missed and late reports |

Read the **PLEASE CHECK** part first. It tells you when a name on your staff list
never appears in the chat, which usually means it is spelled differently there.

## Suggested format for staff

Ask staff to copy this and fill it in:

```
Name:
Date:
Done today:
Issues / blockers:
Plan for tomorrow:
```

Each part then gets its own column in `reports.csv`.

## What counts as a report

- A message in the format above counts. If its date is up to 7 days before it was
  sent, it counts for that date, and is late if that day's deadline had passed. If
  its name is another person on the staff list, it counts for that person.
- An ordinary message counts if it has at least 4 words, so "ok sir" does not. This
  means a chatty message can count as a report. Once your staff use the format, add
  `--format-only` to count nothing else.
- If someone sends several, the first one decides whether they were on time. When a
  day has a report in the format, that person's ordinary messages are ignored.
- A photo or voice note with no text does not count, but it is noted next to the
  person's name.
- An ordinary message sent after midnight counts for the new day.

## Options

| Option | What it does |
| --- | --- |
| `--staff staff.txt` | Who should report. Without it, everyone who wrote in the chat is included |
| `--deadline 18:30` | Marks later reports as late. `6:30pm` also works |
| `--from 2026-12-01 --to 2026-12-31` | Covers only these days |
| `--days-off sun` | Weekdays when no report is expected. Separate with commas: `sat,sun` |
| `--holidays 2026-12-25` | Dates when no report is expected. Separate with commas |
| `--format-only` | Counts only messages in the suggested format |
| `--min-words 4` | Shortest ordinary message that counts |
| `--date-order dmy` | Use `dmy` (day first) or `mdy` (month first) if dates come out wrong |
| `--out FOLDER` | Saves the results somewhere else |

## Keep chats private

Exported chats hold real names, numbers and messages. Do not upload them to GitHub.
The repository's `.gitignore` skips the file names used above, but it cannot
recognize every name, and it does not stop uploads through the GitHub website.

## For developers

No packages are needed. Run the tests from this folder with
`python -m unittest discover -s tests`. Test data must stay invented.
