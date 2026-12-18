import importlib.machinery
import importlib.util
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
import urllib.error

ROOT = Path(__file__).resolve().parents[1]
loader = importlib.machinery.SourceFileLoader("suite_taskmind", str(ROOT / "tools/taskmind"))
spec = importlib.util.spec_from_loader(loader.name, loader)
tm = importlib.util.module_from_spec(spec)
loader.exec_module(tm)

PROJECTS = [
    {"id": "dev", "name": "Development", "parent": "", "path": "Development"},
    {"id": "cal", "name": "CalMind", "parent": "dev", "path": "Development / CalMind"},
    {"id": "n1", "name": "Notes", "parent": "cal", "path": "Development / CalMind / Notes"},
    {"id": "n2", "name": "Notes", "parent": "", "path": "Notes"},
]


class TaskmindTests(unittest.TestCase):
    def test_outline(self):
        got = tm.parse_outline("- First\n> why\n  Sub one\n\t* Sub two\n  > sub note\nSecond\n")
        self.assertEqual(got, [{"title": "First", "notes": "why", "subs": [{"title": "Sub one", "notes": ""},
                                                                            {"title": "Sub two", "notes": "sub note"}]},
                               {"title": "Second", "notes": "", "subs": []}])
        for bad in ("  orphan\n", "> orphan note\n"):
            with self.assertRaises(SystemExit):
                tm.parse_outline(bad)

    def test_project_by_id_path_and_unique_name(self):
        self.assertEqual(tm.find_project(PROJECTS, "cal")["id"], "cal")
        self.assertEqual(tm.find_project(PROJECTS, "calmind")["id"], "cal")
        self.assertEqual(tm.find_project(PROJECTS, "development/calmind/notes")["id"], "n1")
        self.assertEqual(tm.find_project(PROJECTS, "Notes")["id"], "n2", "a full path beats a bare name")
        nested = PROJECTS[:3] + [dict(PROJECTS[3], parent="dev", path="Development / Notes")]
        with self.assertRaisesRegex(SystemExit, "several"):
            tm.find_project(nested, "Notes")
        with self.assertRaisesRegex(SystemExit, "no project"):
            tm.find_project(PROJECTS, "Missing")
        slashed = PROJECTS + [{"id": "io", "name": "I/O", "parent": "dev", "path": "Development / I/O"}]
        self.assertEqual(tm.find_project(slashed, "I/O")["id"], "io", "a name with a slash is found by name")
        self.assertEqual(tm.find_project(slashed, "development / i/o")["id"], "io", "and by its path")
        self.assertEqual(tm.find_project(slashed, "Development/CalMind")["id"], "cal", "loose slashes still work")

    def test_task_by_ticket_id_and_title_prefers_open(self):
        tasks = [{"id": "a", "title": "Ship", "status": "done", "ticket": 7},
                 {"id": "b", "title": "Ship", "status": "todo", "ticket": 0},
                 {"id": "c", "title": "Other", "status": "todo", "ticket": 0}]
        self.assertEqual(tm.find_task("#7", tasks)["id"], "a")
        self.assertEqual(tm.find_task("c", tasks)["id"], "c")
        self.assertEqual(tm.find_task("ship", tasks)["id"], "b")
        with self.assertRaisesRegex(SystemExit, "no task"):
            tm.find_task("#8", tasks)

    def reply(self, error):
        with patch.object(tm, "token", return_value="fixture-secret"):
            with patch.object(tm.urllib.request, "build_opener") as build:
                build.return_value.open.side_effect = error
                with self.assertRaises(SystemExit) as failure:
                    tm.call("POST", {}, {"op": "task.add"})
                self.assertEqual(build.return_value.open.call_count, 1, "never retried")
                self.assertNotIn("fixture-secret", str(failure.exception))
                return str(failure.exception)

    def test_server_refusal_is_shown_but_other_bodies_are_not(self):
        body = io.BytesIO(json.dumps({"ok": False, "error": "A title is needed.", "at": 2}).encode())
        self.assertIn("A title is needed. (change 2)", self.reply(urllib.error.HTTPError("https://x.invalid", 422, "", {}, body)))
        leak = io.BytesIO(json.dumps({"ok": False, "error": "secret detail"}).encode())
        self.assertNotIn("secret detail", self.reply(urllib.error.HTTPError("https://x.invalid", 401, "", {}, leak)))
        self.assertIn("not confirmed", self.reply(urllib.error.HTTPError("https://x.invalid", 500, "", {}, io.BytesIO(b"{}"))))

    def test_https_required(self):
        with patch.object(tm, "API", "http://example.com/taskmind/agent.php"):
            with self.assertRaisesRegex(SystemExit, "HTTPS"):
                tm.call("GET", {})

    def test_setup_existing_project_skips_open_titles_and_references_new_tasks(self):
        calls = []

        def fake(method, query, body=None):
            calls.append((method, query, body))
            if query.get("tasks") == "0":
                return {"ok": True, "projects": PROJECTS}
            if method == "GET":
                return {"ok": True, "me": "sean", "projects": PROJECTS,
                        "tasks": [{"id": "t1", "project": "cal", "parent": "", "title": "Keep", "status": "todo"},
                                  {"id": "s1", "project": "cal", "parent": "t1", "title": "Old sub", "status": "todo"}]}
            return {"ok": True, "results": [{"id": "x"}] * len(body["changes"])}

        outline = io.StringIO("Keep\n  Old sub\n  New sub\nFresh\n  Fresh sub\n")
        with patch.object(tm, "call", fake), patch.object(sys, "stdin", outline), \
                patch.object(sys, "argv", ["taskmind", "setup", "CalMind"]), patch("builtins.print"):
            tm.main()
        self.assertEqual(calls[-1][2]["changes"], [
            {"op": "task.add", "parent": "t1", "title": "New sub", "notes": ""},
            {"op": "task.add", "project": "cal", "title": "Fresh", "notes": ""},
            {"op": "task.add", "parent": "$1", "title": "Fresh sub", "notes": ""}])

    def test_done_skips_deferred_and_saves_once(self):
        calls = []

        def fake(method, query, body=None):
            calls.append(body)
            return {"ok": True, "tasks": [{"id": "a", "title": "A", "status": "todo"}, {"id": "d", "title": "D", "status": "deferred"}]}

        with patch.object(tm, "call", fake), patch("builtins.print"):
            with patch.object(sys, "argv", ["taskmind", "done", "D"]):
                with self.assertRaisesRegex(SystemExit, "Deferred"):
                    tm.main()
            with patch.object(sys, "argv", ["taskmind", "done", "A"]):
                tm.main()
        self.assertEqual(calls[-1], {"op": "batch", "changes": [{"op": "task.update", "id": "a", "fields": {"status": "done"}}]})


    def test_setup_resolves_id_and_refuses_a_path_it_would_make_as_a_name(self):
        calls = []

        def fake(method, query, body=None):
            calls.append(body)
            if query.get("tasks") == "0":
                return {"ok": True, "projects": PROJECTS}
            if method == "GET":
                return {"ok": True, "me": "sean", "projects": PROJECTS, "tasks": []}
            return {"ok": True, "results": [{"id": "x"}] * len(body["changes"])}

        with patch.object(tm, "call", fake), patch("builtins.print"):
            with patch.object(sys, "stdin", io.StringIO("One\n")), patch.object(sys, "argv", ["taskmind", "setup", "cal"]):
                tm.main()
            self.assertEqual(calls[-1]["changes"], [{"op": "task.add", "project": "cal", "title": "One", "notes": ""}])
            with patch.object(sys, "stdin", io.StringIO("One\n")), patch.object(sys, "argv", ["taskmind", "setup", "Development/New"]):
                with self.assertRaisesRegex(SystemExit, "--parent"):
                    tm.main()
            with patch.object(sys, "stdin", io.StringIO("One\n")), patch.object(sys, "argv", ["taskmind", "setup", "New", "--parent", "CalMind"]):
                tm.main()
            self.assertEqual(calls[-1]["changes"][0], {"op": "project.add", "name": "New", "blurb": "", "parent": "cal"})

    def test_sub_of_looks_only_inside_the_named_project(self):
        seen = []

        def fake(method, query, body=None):
            seen.append((query, body))
            if query.get("tasks") == "0":
                return {"ok": True, "projects": PROJECTS}
            if method == "GET":
                return {"ok": True, "tasks": [{"id": "in", "project": "cal", "parent": "", "title": "Parent", "status": "todo"}]}
            return {"ok": True, "id": "new"}

        with patch.object(tm, "call", fake), patch("builtins.print"), \
                patch.object(sys, "argv", ["taskmind", "add", "CalMind", "Child", "--sub-of", "Parent"]):
            tm.main()
        self.assertEqual(seen[1][0].get("project"), "cal")
        self.assertEqual(seen[-1][1]["parent"], "in")


    def test_archived_projects_are_left_out_unless_asked_or_named(self):
        projs = PROJECTS + [{"id": "old", "name": "Old", "parent": "dev", "path": "Development / Old", "archived": True}]
        tasks = [{"id": "t1", "project": "cal", "parent": "", "title": "Live", "status": "todo"},
                 {"id": "t2", "project": "old", "parent": "", "title": "Stale", "status": "todo"}]

        def fake(method, query, body=None):
            return {"ok": True, "me": "sean", "projects": projs, "tasks": [] if query.get("tasks") == "0" else
                    [t for t in tasks if not query.get("project") or t["project"] == query["project"]]}

        def run(*argv):
            out = []
            with patch.object(tm, "call", fake), patch("builtins.print", lambda *x, **k: out.append(" ".join(map(str, x)))), \
                    patch.object(sys, "argv", ["taskmind", *argv]):
                tm.main()
            return "\n".join(out)

        self.assertNotIn("Old", run("projects"))
        self.assertIn("Development / Old  (archived)", run("projects", "--all"))
        self.assertNotIn("Stale", run("tasks"))
        self.assertIn("Stale", run("tasks", "Old"))


if __name__ == "__main__":
    unittest.main()
