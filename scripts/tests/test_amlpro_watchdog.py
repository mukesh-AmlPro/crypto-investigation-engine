import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from uuid import UUID

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
import amlpro_watchdog as watchdog

SESSION = UUID("5b23d32f-10ba-4973-bbdd-31b625cf1c3a")
NOW = datetime(2026, 12, 8, 9, tzinfo=timezone.utc)


class WatchdogTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.state = Path(self.directory.name)

    def tick(self, now=NOW):
        return watchdog.tick(SCRIPTS, self.state, SESSION, now=now)

    @patch.object(watchdog, "run_codex", return_value="turn_completed")
    @patch.object(watchdog, "read_queue")
    def test_next_process_tick_consumes_advanced_checkpoint_once(self, queue, run):
        queue.side_effect = [("a", {"candidate": {"id": "first"}, "status": "ready"}),
                             ("a-docs-only", {"candidate": {"id": "first"}, "status": "ready"}),
                             ("b", {"candidate": {"id": "second"}, "status": "ready"}),
                             ("c", {"candidate": None, "status": "waiting"})]
        self.assertEqual(self.tick(), "turn_completed")
        self.assertEqual(self.tick(NOW + timedelta(minutes=5)), "checkpoint_unchanged")
        self.assertEqual(self.tick(NOW + timedelta(minutes=10)), "turn_completed")
        self.assertEqual(self.tick(NOW + timedelta(minutes=15)), "waiting")
        self.assertEqual([call.args[-1]["id"] for call in run.call_args_list], ["first", "second"])

    @patch.object(watchdog, "read_queue", return_value=("a", {"candidate": {"id": "first"}, "status": "ready"}))
    @patch.object(watchdog, "run_codex")
    def test_backoff_and_emergency_stop(self, run, _queue):
        run.side_effect = ["usage_limited", "turn_completed"]
        self.assertEqual(self.tick(), "usage_limited")
        self.assertEqual(self.tick(NOW + timedelta(minutes=5)), "backoff")
        self.assertEqual(self.tick(NOW + timedelta(hours=2)), "turn_completed")
        (self.state / "STOP").touch()
        self.assertEqual(self.tick(NOW + timedelta(hours=3)), "stopped")
        self.assertEqual(run.call_count, 2)

    @patch.object(watchdog, "read_queue", return_value=("empty", {"candidate": None, "status": "waiting"}))
    def test_crashed_process_releases_os_lock(self, _queue):
        code = ("import sys; from pathlib import Path; import amlpro_watchdog as w\n"
                "with w.single_instance(Path(sys.argv[1])) as locked:\n"
                " print(locked, flush=True)\n"
                " sys.stdin.readline()\n")
        with subprocess.Popen([sys.executable, "-c", code, str(self.state / "watchdog.lock")],
                              cwd=SCRIPTS, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as process:
            try:
                self.assertEqual(process.stdout.readline().strip(), "True")
                self.assertEqual(self.tick(), "already_running")
            finally:
                process.kill()
                process.wait(timeout=5)
        self.assertEqual(self.tick(), "waiting")

    @patch.object(watchdog, "run_codex", return_value="turn_completed")
    @patch.object(watchdog, "read_queue", return_value=("next-queue", {"candidate": {"id": "second"}, "status": "ready"}))
    def test_process_exit_during_turn_recovers_from_latest_queue(self, _queue, run):
        child = """
import os
from pathlib import Path
import sys
from uuid import UUID
import amlpro_watchdog as watchdog

watchdog.read_queue = lambda repo, directory=None: ("first-queue", {"candidate": {"id": "first"}, "status": "ready"})
def interrupted_turn(repo, session, candidate):
    assert candidate["id"] == "first"
    os._exit(73)

watchdog.run_codex = interrupted_turn
watchdog.tick(Path.cwd(), Path(sys.argv[1]), UUID(sys.argv[2]))
"""
        process = subprocess.run([sys.executable, "-c", child, str(self.state), str(SESSION)],
                                 cwd=SCRIPTS, capture_output=True, text=True, timeout=15)
        self.assertEqual(process.returncode, 73, process.stderr)
        self.assertEqual(self.tick(), "turn_completed")
        run.assert_called_once_with(SCRIPTS, SESSION, {"id": "second"})
        state = json.loads((self.state / "state.json").read_text(encoding="utf-8"))
        self.assertEqual((state["queue"], state["slice"]), ("next-queue", "second"))

    @patch.object(watchdog.shutil, "which", return_value="codex")
    @patch.object(watchdog, "runner")
    def test_cli_uses_explicit_persisted_session_and_existing_chatgpt_login(self, call, _which):
        def completed(stdout):
            return subprocess.CompletedProcess([], 0, stdout, "")
        events = "\n".join(json.dumps(event) for event in [
            {"type": "thread.started", "thread_id": str(SESSION)}, {"type": "turn.completed"},
        ])
        call.side_effect = [completed("Logged in using ChatGPT"), completed(events)]
        self.assertEqual(watchdog.run_codex(SCRIPTS, SESSION, {"id": "first"}), "turn_completed")
        args = call.call_args.args[1]
        self.assertEqual(args[-5:], ["exec", "resume", "--json", str(SESSION), "-"])
        self.assertNotIn("OPENAI_API_KEY", call.call_args.kwargs["env"])
        call.reset_mock()
        call.side_effect = [completed("Logged in using an API key")]
        self.assertEqual(watchdog.run_codex(SCRIPTS, SESSION, {"id": "first"}), "chatgpt_login_unavailable")
        self.assertEqual(call.call_count, 1)


if __name__ == "__main__":
    unittest.main()
