"""Render tests for brain-docs/assets/viewer/flow-viewer.html.

Serves the viewer with tests/fixtures/viewer-edge.md as flow.md and reads the
DOM that headless Chrome/Edge renders for a few routes. Skipped when no
Chrome, Chromium or Edge is installed.

Run from the repo root:  python -m unittest discover -s tests
"""
import functools
import html
import http.server
import os
import re
import shutil
import subprocess
import tempfile
import threading
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VIEWER = os.path.join(ROOT, "brain-docs", "assets", "viewer", "flow-viewer.html")
FIXTURE = os.path.join(ROOT, "tests", "fixtures", "viewer-edge.md")
BROWSERS = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "google-chrome", "chromium", "chromium-browser", "microsoft-edge",
]


def find_browser():
    for b in BROWSERS:
        path = b if os.path.isabs(b) else shutil.which(b)
        if path and os.path.exists(path):
            return path
    return None


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


@unittest.skipUnless(find_browser(), "needs Chrome, Chromium or Edge")
class ViewerRenderTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        site = os.path.join(cls.tmp.name, "site", "brain")
        os.makedirs(site)
        shutil.copy(VIEWER, os.path.join(site, "flow-viewer.html"))
        shutil.copy(FIXTURE, os.path.join(site, "flow.md"))
        handler = functools.partial(Quiet, directory=os.path.dirname(site))
        cls.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.httpd.server_address[1]}/brain/flow-viewer.html"
        cls.browser = find_browser()
        cls.cache = {}

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.tmp.cleanup()

    def dom(self, frag):
        if frag not in self.cache:
            out = subprocess.run([
                self.browser, "--headless=new", "--disable-gpu",
                f"--user-data-dir={os.path.join(self.tmp.name, 'profile')}",
                "--virtual-time-budget=4000", "--dump-dom", self.base + frag,
            ], capture_output=True, text=True, encoding="utf-8", timeout=120)
            self.cache[frag] = out.stdout
        return self.cache[frag]

    def text(self, frag):
        body = re.sub(r"<script.*?</script>|<style.*?</style>", "", self.dom(frag), flags=re.S)
        return html.unescape(re.sub(r"<[^>]+>", " ", body))

    def main_html(self, frag):
        d = self.dom(frag)
        start = d.find('id="main"')
        end = d.find('id="details"')
        return d[start:end]

    # 1. the trace keeps effects above the first step and a trailing boundary
    def test_trace_shows_root_effects_and_trailing_boundary(self):
        main = html.unescape(self.main_html("#/flow/first?step=1"))
        self.assertIn("db: SELECT before any step", main)
        self.assertIn("cache: warm after run", main)
        self.assertIn("POST /fire-and-forget", main)

    # 2. a bare symbol across a boundary does not inherit the caller's file
    def test_bare_symbol_after_boundary_has_no_caller_path(self):
        d = self.dom("#/flow/first?step=3")
        details = d[d.find('id="details"'):]
        self.assertIn("handle()", details)
        self.assertNotIn("src/old/thing.ts", details)

    # 3. conditions may contain brackets
    def test_condition_with_brackets(self):
        main = html.unescape(self.main_html("#/flow/first?step=1"))
        self.assertIn("if arr[0] empty", main)
        self.assertNotIn("empty] fallback", main)

    # 4. plain code blocks under Overview are shown
    def test_overview_shows_code_blocks(self):
        self.assertIn("plain code block under overview", self.text("#/overview"))

    # 5. history words inside file paths are not lint warnings
    def test_lint_ignores_history_words_in_paths(self):
        self.assertNotIn('"old"', self.text("#/lint"))


if __name__ == "__main__":
    unittest.main()
