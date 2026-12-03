#!/usr/bin/env python3
"""hooks/waiting-flag.sh: which flag a Stop leaves, so the status line says the right thing.

Runs the real hook with HOME pointed at a temp folder.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

HOOK = os.environ.get(
    "HOOK_UNDER_TEST", os.path.expanduser("~/.claude/hooks/waiting-flag.sh"))
SID = "11111111-2222-3333-4444-555555555555"


def find_bash():
    """Claude Code runs hooks in Git Bash on Windows. A plain `bash` there can be the WSL
    launcher in System32, so take the bash.exe that ships beside git.exe first."""
    if os.name != "nt":
        return "bash"
    git = shutil.which("git")
    cands = []
    if git:
        root = os.path.dirname(os.path.dirname(os.path.realpath(git)))
        cands.append(os.path.join(root, "bin", "bash.exe"))
    cands.append(os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"),
                              "Git", "bin", "bash.exe"))
    for c in cands:
        if os.path.isfile(c):
            return c
    return "bash"


BASH = find_bash()


def run(mode, event, msg, home):
    data = {"session_id": SID, "hook_event_name": event, "last_assistant_message": msg}
    env = dict(os.environ, HOME=home)
    subprocess.run([BASH, HOOK, mode], input=json.dumps(data), text=True,
                   env=env, check=True, timeout=30)
    d = os.path.join(home, ".claude", ".statusline-state")
    return (os.path.exists(os.path.join(d, "waiting-" + SID)),
            os.path.exists(os.path.join(d, "working-" + SID)),
            os.path.exists(os.path.join(d, "closed-" + SID)))


WORKING = (False, True, False)
WAITING = (True, False, False)
CLOSED = (False, False, True)
# close-session's own confirmation lines, as they ended a real closed turn
SECT = chr(0xA7)
CLOSE_LINE = ("**" + SECT + " STOPPED: the fixes are built but not committed. You: open a "
              "fresh session. " + SECT + "**\n\nThis session is wrapped up (also ran "
              "close-session), you can close the window whenever.\n\n"
              "**Session saved (with close-session)**")
CASES = [
    # a turn that ends on a bare "You: nothing yet."
    ("set", "Stop", "**Done:** pin.\n\n**Now:** suite.\n\n**You:** nothing yet.", WORKING),
    ("set", "Stop", "**You:** nothing yet, I'm still working.", WORKING),
    ("set", "Stop", "You: nothing yet. I" + chr(0x2019) + "m still working.", WORKING),
    # twins that must stay "waiting"
    ("set", "Stop", "**You:** your turn. Pick one: 1, 2 or 3.", WAITING),
    ("set", "Stop", "Nothing yet has been deployed. **You:** run the release.", WAITING),
    ("set", "Notification", "**You:** nothing yet.", WAITING),
    # a turn that ends on close-session's confirmation: closed, not waiting
    ("set", "Stop", CLOSE_LINE, CLOSED),
    ("set", "Stop", "Done.\n\n## **Session saved (with close-session)**", CLOSED),
    ("set", "Stop", "This session is wrapped up (also ran close-session).", CLOSED),
    # twins: a save with no close, or a mention of the command, still wait
    ("set", "Stop", "**Session saved**\n\n**You:** run /close-session when ready.", WAITING),
    ("set", "Stop", "Context saved. Run close-session next.", WAITING),
    ("set", "Notification", CLOSE_LINE, WAITING),
]

fails = 0
for mode, event, msg, want in CASES:
    with tempfile.TemporaryDirectory() as home:
        got = run(mode, event, msg, home)
    ok = got == want
    fails += not ok
    print(("ok   " if ok else "FAIL ") + f"{event}: {msg[-45:]!r} -> waiting={got[0]} "
          f"working={got[1]} closed={got[2]}")

EXTRA = 0
for first in ("**You:** nothing yet.", CLOSE_LINE):
    with tempfile.TemporaryDirectory() as home:
        run("set", "Stop", first, home)
        got = run("clear", "UserPromptSubmit", "", home)
    ok = got == (False, False, False)
    fails += not ok
    EXTRA += 1
    print(("ok   " if ok else "FAIL ") + f"clear removes every flag after {first[-30:]!r}")

# a closed session that gets a new prompt and an ordinary reply waits again
with tempfile.TemporaryDirectory() as home:
    run("set", "Stop", CLOSE_LINE, home)
    run("clear", "UserPromptSubmit", "", home)
    got = run("set", "Stop", "**You:** your turn.", home)
ok = got == WAITING
fails += not ok
EXTRA += 1
print(("ok   " if ok else "FAIL ") + "a reply after the close waits again")

print(f"{len(CASES) + EXTRA - fails}/{len(CASES) + EXTRA} passed")
sys.exit(1 if fails else 0)
