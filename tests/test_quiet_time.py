"""Quiet time: a timing test gets a quiet machine or is skipped, and nothing waits for ever."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools/quiet-time.sh"
SHELLS = [s for s in ("sh", "dash") if shutil.which(s)]
# A process of the test's own; `exec` so that the pid we know is the one that holds.
SLEEP = [sys.executable, "-c", "import time; time.sleep(60)"]


@unittest.skipUnless(SHELLS, "needs a POSIX shell")
class QuietTime(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)
        self.mark, self.busy = self.dir / "mark", self.dir / "busy"
        self.load(5)
        self.env = {**os.environ, "MIND_QUIET_LOCK": self.mark.as_posix(), "MIND_QUIET_BUSY": self.busy.as_posix(),
                    "MIND_QUIET_SETTLE": "2", "MIND_QUIET_TURN": "20", "MIND_QUIET_YIELD": "30"}
        self.env.pop("MIND_QUIET_IN", None)

    def load(self, percent):
        self.busy.write_bytes(b"%d\n" % percent)

    def start(self, *args, shell="sh", **env):
        p = subprocess.Popen([shutil.which(shell), str(SCRIPT), *map(str, args)], text=True, encoding="utf-8",
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, env={**self.env, **env})
        self.addCleanup(lambda: (p.poll() is None and p.kill(), p.communicate()))
        return p

    def call(self, *args, shell="sh", **env):
        p = self.start(*args, shell=shell, **env)
        out, err = p.communicate(timeout=50)
        return p.returncode, out, err

    def holder(self):
        p = subprocess.Popen(SLEEP)
        self.addCleanup(lambda: (p.poll() is None and p.kill(), p.wait()))
        return p

    def until(self, what, seconds=15):
        end = time.monotonic() + seconds
        while not what():
            self.assertLess(time.monotonic(), end, "never happened")
            time.sleep(0.05)

    def test_a_test_runs_in_quiet_time_and_gives_it_back(self):
        for shell in SHELLS:
            with self.subTest(shell=shell):
                code, out, err = self.call("run", "cost", "--", "sh", "-c", 'cat "$MIND_QUIET_LOCK"; exit 3', shell=shell)
                self.assertEqual(3, code, err)
                self.assertTrue(out.strip().endswith("\tcost"), out)
                self.assertFalse(self.mark.exists())

    def test_a_heavy_job_waits_for_the_test_and_then_goes_on(self):
        for shell in SHELLS:
            with self.subTest(shell=shell):
                holder = self.holder()
                self.assertEqual(0, self.call("begin", holder.pid, "cost", shell=shell)[0])
                job = self.start("yield", "round check", shell=shell)
                time.sleep(2.5)
                self.assertIsNone(job.poll(), "the job did not wait")
                self.assertEqual(0, self.call("end", holder.pid, shell=shell)[0])
                self.assertIn("round check: waiting for a timing test to finish (cost)", job.communicate(timeout=10)[1])

    def test_a_dead_holder_is_cleared(self):
        for shell in SHELLS:
            with self.subTest(shell=shell):
                holder = self.holder()
                self.call("begin", holder.pid, "dead", shell=shell)
                holder.kill()
                holder.wait()
                self.assertTrue(self.mark.exists())
                self.assertEqual(0, self.call("yield", shell=shell)[0])
                code, out, err = self.call("run", "next", "--", "sh", "-c", 'cat "$MIND_QUIET_LOCK"', shell=shell)
                self.assertEqual((0, True), (code, "next" in out), err)

    def test_a_holder_that_takes_too_long_is_passed_over(self):
        holder = self.holder()
        self.call("begin", holder.pid, "slow", MIND_QUIET_HOLD="2")
        time.sleep(3)
        started = time.monotonic()
        self.assertEqual(0, self.call("yield")[0])
        self.assertEqual(0, self.call("run", "next", "--", "sh", "-c", "exit 0")[0])
        self.assertLess(time.monotonic() - started, 15)

    def test_no_wait_is_endless(self):
        holder = self.holder()
        self.call("begin", holder.pid, "first")
        started = time.monotonic()
        self.assertEqual(0, self.call("yield", MIND_QUIET_YIELD="2")[0])
        code, out, _ = self.call("run", "second", "--", "sh", "-c", "exit 0", MIND_QUIET_TURN="2")
        self.assertEqual(77, code)
        self.assertIn("SKIPPED second: another timing test (first)", out)
        self.assertLess(time.monotonic() - started, 25)

    def test_two_tests_never_have_it_together(self):
        log = (self.dir / "log").as_posix()
        body = f'echo in >>"{log}"; sleep 1; echo out >>"{log}"'
        runs = [self.start("run", f"t{i}", "--", "sh", "-c", body) for i in range(3)]
        for p in runs:
            p.communicate(timeout=50)
            self.assertEqual(0, p.returncode)
        self.assertEqual(["in", "out"] * 3, Path(log).read_text().split())

    def test_a_busy_machine_skips_with_the_reason_and_the_load(self):
        self.load(97)
        ran = self.dir / "ran"
        for shell in SHELLS:
            with self.subTest(shell=shell):
                code, out, _ = self.call("run", "cost", "--", "touch", ran.as_posix(), shell=shell)
                self.assertEqual(77, code)
                self.assertRegex(out, r"SKIPPED cost: the machine is under heavy load, [\d.]+ of \d+ cores busy "
                                      r"\(limit [\d.]+\), load average [\d.]+; waited \d+ s")
                self.assertFalse(ran.exists())
                self.assertFalse(self.mark.exists())

    def test_it_waits_for_the_machine_to_go_quiet(self):
        self.load(97)
        run = self.start("run", "cost", "--", "sh", "-c", "exit 0", MIND_QUIET_SETTLE="30")
        self.until(self.mark.exists)
        time.sleep(2)
        self.assertIsNone(run.poll())
        self.load(5)
        run.communicate(timeout=20)
        self.assertEqual(0, run.returncode)

    def test_a_second_skip_does_not_hold_everyone_up_again(self):
        self.load(97)
        self.assertEqual(77, self.call("run", "one", "--", "true")[0])
        started = time.monotonic()
        self.assertEqual(77, self.call("run", "two", "--", "true", MIND_QUIET_SETTLE="40")[0])
        self.assertLess(time.monotonic() - started, 25)

    def test_a_failure_is_run_again_only_when_the_machine_got_busy(self):
        count = self.dir / "count"
        fails = f'echo x >>"{count.as_posix()}"; exit 1'
        self.assertEqual(1, self.call("run", "cost", "--", "sh", "-c", fails)[0])
        self.assertEqual(1, len(count.read_text().split()), "a failure on a quiet machine stands")
        busy = self.busy.as_posix()
        recovers = f'echo x >>"{count.as_posix()}"; [ "$(wc -l <"{count.as_posix()}")" -ge 3 ] && exit 0; echo 97 >"{busy}"; exit 1'
        run = self.start("run", "cost", "--", "sh", "-c", recovers, MIND_QUIET_SETTLE="30")
        self.until(lambda: len(count.read_text().split()) == 2)
        time.sleep(2)
        self.load(5)
        run.communicate(timeout=20)
        self.assertEqual((0, 3), (run.returncode, len(count.read_text().split())))

    def test_a_failure_never_becomes_a_skip(self):
        busy = self.busy.as_posix()
        code, out, err = self.call("run", "cost", "--", "sh", "-c", f'echo 97 >"{busy}"; exit 4')
        self.assertEqual(4, code)
        self.assertIn("the failure stands", err)

    def test_inside_its_own_quiet_time_nothing_waits(self):
        inner = f'sh "{SCRIPT.as_posix()}" yield && sh "{SCRIPT.as_posix()}" run inner -- sh -c "exit 5"'
        started = time.monotonic()
        self.assertEqual(5, self.call("run", "outer", "--", "sh", "-c", inner)[0])
        self.assertLess(time.monotonic() - started, 15)

    def test_the_real_measure_reads_this_machine(self):
        env = {"MIND_QUIET_BUSY": "", "MIND_QUIET_LIMIT": "100"}
        code, out, _ = self.call("busy", **env)
        self.assertEqual(0, code)
        self.assertRegex(out, r"^[\d.]+ of \d+ cores busy \(limit [\d.]+\), load average [\d.]+")

    @unittest.skipUnless(os.environ.get("QUIET_REAL_LOAD"), "loads every core for a few seconds: QUIET_REAL_LOAD=1")
    def test_real_load_skips(self):
        """Every core kept busy for a few seconds, for real: this is what the skip is for."""
        spin = [subprocess.Popen([sys.executable, "-c", "import time; e = time.time() + 12\nwhile time.time() < e: pass"])
                for _ in range(os.cpu_count())]
        try:
            code, out, _ = self.call("run", "cost", "--", "true", MIND_QUIET_BUSY="", MIND_QUIET_LIMIT="80")
        finally:
            for p in spin:
                p.kill()
                p.wait()
        self.assertEqual(77, code, out)
        self.assertIn("under heavy load", out)

    @unittest.skipUnless(shutil.which("node"), "needs Node")
    def test_node_tests_are_skipped_not_passed(self):
        file = self.dir / "a.test.cjs"
        file.write_text(f"""const test = require('node:test'), fs = require('node:fs');
const {{ quietTest, yieldToQuiet }} = require({json.dumps((ROOT / 'tools/quiet-time.cjs').as_posix())});
test('timed', t => quietTest(t, async () => {{
  if (!fs.existsSync(process.env.MIND_QUIET_LOCK)) throw Error('no quiet time');
  await yieldToQuiet();                                      // its own: no wait
  if (process.env.FAIL) throw Error('too slow');
}}));
""", encoding="utf-8")
        def run(**env):
            p = subprocess.run(["node", "--test", "--test-reporter=tap", str(file)], capture_output=True, text=True,
                               encoding="utf-8", timeout=60, env={**self.env, **env})
            return p.returncode, p.stdout
        code, out = run()
        self.assertEqual(0, code, out)
        self.assertRegex(out, r"# pass 1\n")
        code, out = run(FAIL="1")
        self.assertEqual(1, code, out)
        self.load(97)
        code, out = run()
        self.assertRegex(out, r"# SKIP timed: the machine is under heavy load, [\d.]+ of \d+ cores busy")
        self.assertRegex(out, r"# pass 0\n")
        self.assertRegex(out, r"# skipped 1\n")
        self.assertFalse(self.mark.exists())


if __name__ == "__main__":
    unittest.main()
