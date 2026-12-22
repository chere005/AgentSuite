import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "skills/discord-to-notemind/scripts/build-notepad.cjs"


def message_id(milliseconds):
    return str((milliseconds - 1420070400000) << 22)


def message(number, parts, images=0, author="tester", extras=()):
    body = {"t": "Group", "i": f"message-content-{number}", "k": parts}
    buttons = [{"t": "Button", "n": "Image", "c": "clickableWrapper_x", "k": [{"t": "Image", "n": "Image"}]} for _ in range(images)]
    known = [{"t": "Button", "n": "Modify Attachment"}] if images else []
    accessories = {"t": "Group", "i": f"message-accessories-{number}", "k": [*buttons, *known, *extras]}
    name = [{"t": "Button", "n": author, "c": "username_x"}] if author else []
    return {"t": "ListItem", "k": [*name, body, accessories]}


class DiscordToNoteMindTests(unittest.TestCase):
    def build(self, messages, pictures=(), marks=None):
        with tempfile.TemporaryDirectory() as folder:
            work = Path(folder)
            (work / "raw").mkdir()
            (work / "img").mkdir()
            for number, tree in messages.items():
                # Windows PowerShell writes a byte order mark.
                (work / "raw" / f"{number}.json").write_text(json.dumps(tree), encoding="utf-8-sig")
            for picture in pictures:
                (work / "img" / f"{picture}.jpg").write_bytes(b"\xff\xd8\xff")
            command = [os.environ.get("NODE_EXE") or shutil.which("node"), str(SCRIPT), "--work", folder, "--title", "#a_channel"]
            if marks:
                (work / "marks.json").write_text(json.dumps(marks), encoding="utf-8")
                command += ["--marks", str(work / "marks.json")]
            done = subprocess.run(command, env={**os.environ, "TZ": "UTC"}, capture_output=True, text=True, encoding="utf-8", check=True)
            return (work / "preview.md").read_text(encoding="utf-8"), json.loads(done.stdout)

    def test_days_times_authors_and_images_are_in_order(self):
        base = 1767225600000  # 2026-01-01 00:00 UTC
        first, second, third, start = (message_id(base + offset) for offset in (60000, 61000, 90000000, 0))
        text, report = self.build({
            third: message(third, [{"t": "Text", "n": "next day"}]),
            first: message(first, [{"t": "Text", "n": "one * two\n- three"}]),
            second: message(second, [], images=2, author=None),
            start: {"t": "Group", "k": [{"t": "Text", "n": "This is the start of the channel."}]},
        }, [f"{second}-0", f"{second}-1"])
        self.assertEqual(text.split("\n\n"), [
            "**#a\\_channel**", "## January 1, 2026", "12:01 AM — tester — one \\* two", "\\- three", "tester —",
            "![Image](assets/image-1.jpg)", "![Image](assets/image-2.jpg)", "## January 2, 2026", "1:00 AM — tester — next day\n"])
        self.assertEqual(report, {"messages": 3, "images": 2, "missingImages": [], "formattedRunsToCheck": [], "otherContentToCheck": []})

    def test_what_cannot_be_copied_is_reported(self):
        number, other = message_id(1767225600000), message_id(1767225700000)
        run = {"t": "Group", "k": [{"t": "Text", "n": "gone"}]}
        stamp = {"t": "Group", "c": "timestamp_x", "k": [{"t": "Text", "n": "(edited)"}]}
        emoji = {"t": "Button", "n": "🙂", "c": "emojiContainer_x", "k": [{"t": "Image", "n": "🙂"}]}
        messages = {
            number: message(number, [{"t": "Text", "n": "kept "}, run, emoji, stamp], images=1),
            other: message(other, [], extras=[{"t": "Hyperlink", "n": "clip.mp4"}]),
        }
        text, report = self.build(messages)
        self.assertIn("kept gone🙂\n", text)
        self.assertEqual(report["missingImages"], [f"{number}-0"])
        self.assertEqual(report["formattedRunsToCheck"], [number])
        self.assertEqual(report["otherContentToCheck"], [other])
        text, report = self.build(messages, marks={number: ["~~"]})
        self.assertIn("kept ~~gone~~🙂\n", text)
        self.assertEqual(report["formattedRunsToCheck"], [])


if __name__ == "__main__":
    unittest.main()
