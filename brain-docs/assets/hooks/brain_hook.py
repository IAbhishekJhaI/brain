"""brain-docs hook: make Claude update brain/ before it ends a turn that changed code.

Registered twice in .claude/settings(.local).json:

  PostToolUse  (Write|Edit|MultiEdit|NotebookEdit)  ->  brain_hook.py record
  Stop                                              ->  brain_hook.py stop

`record` notes each file Claude writes, sorted into "code" (anything in the
project outside brain/, .claude/ and CLAUDE*.md) and "brain" (inside brain/).
The notes live in <tempdir>/brain-docs/<session_id>.json.

`stop` reads those notes when Claude tries to end its turn:
  - no code changed, or code and brain both changed -> let it stop
  - code changed but brain/ did not                 -> send it back once with
    the list of files and what to update
  - stop_hook_active (already sent back once)       -> let it stop
Every allowed stop clears the notes, so each turn starts clean.

Contract: this hook must NEVER break or block a real edit. Any error is
swallowed and the process exits 0 with no output. It is a no-op in a project
without a brain/ folder. Python 3 standard library only.
"""
import json
import os
import re
import sys
import tempfile

EDIT_TOOLS = {"Write", "Edit", "MultiEdit", "NotebookEdit"}
MAX_LISTED = 8


def _project_root(payload):
    root = os.environ.get("CLAUDE_PROJECT_DIR") or payload.get("cwd") or os.getcwd()
    return os.path.abspath(root)


def _marker_path(session_id):
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", str(session_id or "default"))[:120]
    return os.path.join(tempfile.gettempdir(), "brain-docs", safe + ".json")


def _load(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            return {"code": list(data.get("code") or []), "brain": list(data.get("brain") or [])}
    except (OSError, ValueError):
        pass
    return {"code": [], "brain": []}


def _save(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f)
    os.replace(tmp, path)


def _clear(path):
    try:
        os.remove(path)
    except OSError:
        pass


def _classify(root, file_path):
    """Return ("code" | "brain" | None, path relative to the project root)."""
    path = os.path.abspath(file_path)
    try:
        rel = os.path.relpath(path, root)
    except ValueError:  # different drive on Windows
        return None, None
    if rel == os.curdir or rel.startswith(os.pardir):
        return None, None  # outside the project: plans, memory, scratch files
    parts = rel.replace("\\", "/").split("/")
    rel = "/".join(parts)
    if parts[0].lower() == "brain":
        return "brain", rel
    if parts[0].lower() == ".claude" or re.match(r"(?i)^claude(\..*)?\.md$", parts[-1]):
        return None, rel
    return "code", rel


def record(payload):
    if payload.get("tool_name") and payload.get("tool_name") not in EDIT_TOOLS:
        return
    tool_input = payload.get("tool_input") or {}
    file_path = tool_input.get("file_path") or tool_input.get("notebook_path")
    if not isinstance(file_path, str) or not file_path:
        return
    root = _project_root(payload)
    if not os.path.isdir(os.path.join(root, "brain")):
        return
    bucket, rel = _classify(root, file_path)
    if bucket is None:
        return
    marker = _marker_path(payload.get("session_id"))
    data = _load(marker)
    if rel not in data[bucket]:
        data[bucket].append(rel)
        _save(marker, data)


def _reason(root, code_files):
    team = os.path.isdir(os.path.join(root, "brain", "decisions"))
    decisions = "brain/decisions/ (one file per decision)" if team else "brain/decisions.md"
    listed = ", ".join(code_files[:MAX_LISTED])
    more = len(code_files) - MAX_LISTED
    if more > 0:
        listed += f" and {more} more"
    return (
        f"You changed code this turn ({listed}) but did not update brain/. "
        "Before you finish, per the brain rule in CLAUDE.md: "
        f"log each meaningful choice in {decisions} as D/W/A/T; "
        "re-trace any brain/flow.md section whose execution path changed; "
        "add new risks or limits to brain/todo.md and check off items this work fixed. "
        "If nothing here is worth recording (a typo, formatting, a rename), "
        "say so in one line and stop."
    )


def stop(payload):
    marker = _marker_path(payload.get("session_id"))
    root = _project_root(payload)
    if payload.get("stop_hook_active") or not os.path.isdir(os.path.join(root, "brain")):
        _clear(marker)
        return
    data = _load(marker)
    if data["code"] and not data["brain"]:
        print(json.dumps({"decision": "block", "reason": _reason(root, data["code"])}))
        return
    _clear(marker)


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    try:
        payload = json.load(sys.stdin)
    except Exception:
        return 0
    if not isinstance(payload, dict):
        return 0
    if mode == "record":
        record(payload)
    elif mode == "stop":
        stop(payload)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        sys.exit(0)  # never break a turn because of this hook
