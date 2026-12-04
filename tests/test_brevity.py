import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


def user_record(content, **metadata):
    return {"type": "user", "message": {"content": content}, **metadata}


class BrevityTests(unittest.TestCase):
    def hook(self, message, *, transcript_message="Done.", transcript_records=(), active=False, mode="block"):
        with tempfile.TemporaryDirectory() as directory:
            transcript = Path(directory) / "transcript.jsonl"
            assistant_record = {"type": "assistant", "message": {
                "content": [{"type": "text", "text": transcript_message}]}}
            transcript.write_text("".join(json.dumps(record) + "\n"
                for record in (*transcript_records, assistant_record)), encoding="utf-8")
            payload = {"transcript_path": str(transcript), "stop_hook_active": active}
            if message is not None:
                payload["last_assistant_message"] = message
            result = subprocess.run([sys.executable, str(ROOT / "hooks/brevity.py")],
                input=json.dumps(payload), text=True, capture_output=True, timeout=10,
                env={**os.environ, "AGENTSUITE_BREVITY_MODE": mode})
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads(result.stdout) if result.stdout.strip() else {}

    def test_current_payload_wins_over_stale_transcript(self):
        self.assertEqual(self.hook("Long response. " * 100).get("decision"), "block")

    def test_short_current_response_wins_over_old_long_response(self):
        self.assertEqual(self.hook("Done.", transcript_message="Long. " * 200), {})

    def test_warning_does_not_block_overlong_reply(self):
        response = self.hook("Explanation. " * 100, mode="warn")
        self.assertNotIn("decision", response)
        self.assertIn("systemMessage", response)

    def test_requested_explanation_is_exempt(self):
        for request in ("Can you please explain how this works?", "Why?", "How does this work?", "What happened?"):
            with self.subTest(request=request):
                self.assertEqual(self.hook("Explanation. " * 100,
                    transcript_records=[user_record(request)]), {})

    def test_tool_result_does_not_hide_explanation_request(self):
        records = [user_record([{"type": "text", "text": "Please explain the result."}]),
            user_record([{"type": "tool_result", "content": "Fixture output"}])]
        self.assertEqual(self.hook(None, transcript_records=records,
            transcript_message="Explanation. " * 100), {})

    def test_latest_human_request_controls_exemption(self):
        records = [user_record("Please explain how the script works."),
            user_record("Run the script.\n```\nExplain this line.\n```"),
            user_record([{"type": "tool_result", "content": "What does this do?"},
                {"type": "text", "text": "Please explain the result."}]),
            user_record("Walk me through it.", isMeta=True), user_record("Explain.", isSidechain=True)]
        self.assertEqual(self.hook("Long response. " * 100, transcript_records=records).get("decision"), "block")

    def test_continuation_never_loops(self):
        self.assertEqual(self.hook("Long. " * 200, active=True), {})

    def test_code_tables_and_paths_are_exempt(self):
        response = "~~~text\n" + "code\n" * 20 + "~~~\n"
        response += "\n".join("| row | value |" for _ in range(10))
        response += "\n" + "\n".join("/fixture/file%d.txt" % n for n in range(10))
        self.assertEqual(self.hook(response, transcript_message=response), {})

    def test_older_payload_uses_transcript(self):
        self.assertEqual(self.hook(None, transcript_message="Long. " * 200).get("decision"), "block")

    def test_disabled_hook(self):
        self.assertEqual(self.hook("Long. " * 200, transcript_message="Long. " * 200, mode="off"), {})


if __name__ == "__main__":
    unittest.main()
