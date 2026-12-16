"""Rebuild docs/media/flow-viewer.gif from docs/demo/flow.md.

Serves the skill's viewer and the demo flow.md from a temp folder, takes a
headless Chrome/Edge screenshot of each viewer state in FRAMES, and stitches
them into a GIF with ffmpeg.

Needs: Python 3, ffmpeg on PATH, and Chrome or Edge installed.
Run from anywhere:  python docs/make_viewer_gif.py
"""
import functools
import http.server
import os
import shutil
import subprocess
import sys
import tempfile
import threading

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VIEWER = os.path.join(ROOT, "brain-docs", "assets", "viewer", "flow-viewer.html")
DEMO_FLOW = os.path.join(ROOT, "docs", "demo", "flow.md")
OUT = os.path.join(ROOT, "docs", "media", "flow-viewer.gif")

WIDTH, HEIGHT = 1280, 800
SECONDS_PER_FRAME = 1.6

# (viewer hash, how many frame-lengths to hold it)
FRAMES = [
    ("#/overview", 2),
    ("#/flow/checkout?step=1", 1),
    ("#/flow/checkout?step=2", 1),
    ("#/flow/checkout?step=4", 1),
    ("#/flow/checkout?step=6", 1),
    ("#/flow/checkout?step=4&present=1", 2),
    ("#/flow/sign-in?step=1", 1),
    ("#/flow/sign-in?step=4", 1),
    ("#/flow/payment?step=1", 1),
    ("#/flow/payment?step=3", 1),
    ("#/flow/search?step=1", 1),
    ("#/flow/search?step=3", 1),
    ("#/files", 2),
]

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
    sys.exit("No Chrome, Chromium or Edge found.")


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def serve(folder):
    handler = functools.partial(QuietHandler, directory=folder)
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def main():
    if not shutil.which("ffmpeg"):
        sys.exit("ffmpeg not found on PATH.")
    browser = find_browser()
    with tempfile.TemporaryDirectory() as tmp:
        site = os.path.join(tmp, "site")
        os.makedirs(os.path.join(site, "brain"))
        shutil.copy(VIEWER, os.path.join(site, "brain", "flow-viewer.html"))
        shutil.copy(DEMO_FLOW, os.path.join(site, "brain", "flow.md"))
        httpd = serve(site)
        base = f"http://127.0.0.1:{httpd.server_address[1]}/brain/flow-viewer.html"

        shots = os.path.join(tmp, "shots")
        os.makedirs(shots)
        concat = []
        for i, (frag, hold) in enumerate(FRAMES):
            png = os.path.join(shots, f"{i:03d}.png")
            subprocess.run([
                browser, "--headless=new", "--disable-gpu", "--hide-scrollbars",
                "--force-device-scale-factor=1", f"--window-size={WIDTH},{HEIGHT}",
                f"--user-data-dir={os.path.join(tmp, 'profile')}",
                "--virtual-time-budget=5000", f"--screenshot={png}", base + frag,
            ], check=True, capture_output=True, timeout=120)
            print(f"shot {i + 1}/{len(FRAMES)}  {frag}")
            concat.append(f"file '{png.replace(os.sep, '/')}'\nduration {SECONDS_PER_FRAME * hold}")
        httpd.shutdown()
        # the concat demuxer ignores the last duration unless the file repeats
        concat.append(f"file '{os.path.join(shots, f'{len(FRAMES) - 1:03d}.png').replace(os.sep, '/')}'")
        listing = os.path.join(tmp, "frames.txt")
        with open(listing, "w", encoding="utf-8") as f:
            f.write("\n".join(concat) + "\n")

        os.makedirs(os.path.dirname(OUT), exist_ok=True)
        scale = "scale=960:-1:flags=lanczos"
        subprocess.run([
            "ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", listing,
            "-vf", f"{scale},split[a][b];[a]palettegen=stats_mode=full[p];[b][p]paletteuse=dither=none",
            "-loop", "0", OUT,
        ], check=True)
    print(f"wrote {os.path.relpath(OUT, ROOT)}  ({os.path.getsize(OUT) // 1024} KB)")


if __name__ == "__main__":
    main()
