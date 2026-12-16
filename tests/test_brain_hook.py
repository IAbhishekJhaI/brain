"""Tests for brain-docs/assets/hooks/brain_hook.py.

Run from the repo root:  python -m unittest discover -s tests
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HOOK = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "brain-docs", "assets", "hooks", "brain_hook.py",
)


class BrainHookTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        base = self._tmp.name
        self.project = os.path.join(base, "project")
        self.temp = os.path.join(base, "temp")
        os.makedirs(os.path.join(self.project, "brain"))
        os.makedirs(self.temp)
        self.env = dict(os.environ)
        self.env.update(CLAUDE_PROJECT_DIR=self.project, TMPDIR=self.temp, TEMP=self.temp, TMP=self.temp)

    def tearDown(self):
        self._tmp.cleanup()

    # -- helpers
    def run_hook(self, mode, payload):
        data = payload if isinstance(payload, str) else json.dumps(payload)
        return subprocess.run(
            [sys.executable, HOOK, mode], input=data, capture_output=True,
            text=True, env=self.env, timeout=30,
        )

    def edit(self, *parts, tool="Edit"):
        path = os.path.join(self.project, *parts)
        r = self.run_hook("record", {
            "session_id": "s1", "hook_event_name": "PostToolUse",
            "tool_name": tool, "tool_input": {"file_path": path},
        })
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout, "")

    def stop(self, active=False):
        r = self.run_hook("stop", {
            "session_id": "s1", "hook_event_name": "Stop", "stop_hook_active": active,
        })
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.strip()

    # -- cases
    def test_no_edits_allows_stop(self):
        self.assertEqual(self.stop(), "")

    def test_code_edit_without_brain_update_blocks(self):
        self.edit("api", "orders.py")
        self.edit("web", "Cart.tsx", tool="Write")
        out = json.loads(self.stop())
        self.assertEqual(out["decision"], "block")
        self.assertIn("api/orders.py", out["reason"])
        self.assertIn("web/Cart.tsx", out["reason"])
        self.assertIn("brain/decisions.md", out["reason"])

    def test_block_is_repeated_until_brain_is_touched(self):
        self.edit("api", "orders.py")
        self.assertTrue(self.stop())
        self.assertTrue(self.stop())

    def test_code_and_brain_edit_allows_stop(self):
        self.edit("api", "orders.py")
        self.edit("brain", "decisions.md")
        self.assertEqual(self.stop(), "")

    def test_brain_edit_after_block_allows_stop_and_resets(self):
        self.edit("api", "orders.py")
        self.assertTrue(self.stop())
        self.edit("brain", "flow.md")
        self.assertEqual(self.stop(), "")
        # next turn starts clean
        self.assertEqual(self.stop(), "")

    def test_only_brain_edits_allow_stop(self):
        self.edit("brain", "todo.md")
        self.assertEqual(self.stop(), "")

    def test_ignored_paths_do_not_count_as_code(self):
        self.edit("CLAUDE.md")
        self.edit("CLAUDE.local.md")
        self.edit(".claude", "settings.local.json")
        self.assertEqual(self.stop(), "")

    def test_files_outside_project_do_not_count(self):
        r = self.run_hook("record", {
            "session_id": "s1", "tool_name": "Write",
            "tool_input": {"file_path": os.path.join(self.temp, "plan.md")},
        })
        self.assertEqual(r.returncode, 0)
        self.assertEqual(self.stop(), "")

    def test_stop_hook_active_always_allows_and_resets(self):
        self.edit("api", "orders.py")
        self.assertEqual(self.stop(active=True), "")
        self.assertEqual(self.stop(), "")

    def test_no_brain_folder_is_a_no_op(self):
        os.rmdir(os.path.join(self.project, "brain"))
        self.edit("api", "orders.py")
        self.assertEqual(self.stop(), "")

    def test_team_brain_names_decisions_folder(self):
        os.makedirs(os.path.join(self.project, "brain", "decisions"))
        self.edit("api", "orders.py")
        reason = json.loads(self.stop())["reason"]
        self.assertIn("brain/decisions/", reason)
        self.assertNotIn("brain/decisions.md", reason)

    def test_long_file_list_is_truncated(self):
        for i in range(12):
            self.edit("src", f"m{i}.py")
        reason = json.loads(self.stop())["reason"]
        self.assertIn("and 4 more", reason)

    def test_sessions_are_independent(self):
        self.edit("api", "orders.py")
        r = self.run_hook("stop", {"session_id": "other", "stop_hook_active": False})
        self.assertEqual(r.stdout.strip(), "")

    def test_bad_input_never_fails(self):
        for mode in ("record", "stop", "bogus"):
            for payload in ("", "not json", "[]", json.dumps({"tool_input": None})):
                r = self.run_hook(mode, payload)
                self.assertEqual(r.returncode, 0, (mode, payload, r.stderr))
                self.assertEqual(r.stdout, "", (mode, payload))


if __name__ == "__main__":
    unittest.main()
