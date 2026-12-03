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


def run(mode, event, msg, home, tasks=None):
    data = {"session_id": SID, "hook_event_name": event, "last_assistant_message": msg}
    if tasks is not None:
        data["background_tasks"] = tasks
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
# close-session's confirmation lines, as the skill prints them
SECT = chr(0xA7)
CLOSE_LINE = ("**" + SECT + " DONE: the change is finished. You: your turn. " + SECT + "**"
              "\n\nThis session is wrapped up (also ran "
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
    # twins that must stay "waiting": a save with no close, or a mention of the command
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

# Background work in flight: the Stop input's background_tasks list decides, whatever the
# message says. Shapes follow the docs' example entry (id, type, status, command).
NEXT_MSG = "Next: the long run ends, then I read its results and fix what it finds."
SHELL = {"id": "b1", "type": "shell", "status": "running", "description": "long run",
         "command": "python3 run_checks.py"}
AGENT = {"id": "a1", "type": "subagent", "status": "running", "description": "reviewer"}
DONE_SHELL = dict(SHELL, status="completed")
TASK_CASES = [
    # no `You:` line, two shells still running
    ("Stop", NEXT_MSG, [SHELL, dict(SHELL, id="b2")], WORKING),
    ("Stop", NEXT_MSG, [AGENT], WORKING),
    ("Stop", "**You:** your turn. Pick one: 1, 2 or 3.", [dict(SHELL, status="pending")],
     WORKING),
    # twins that must stay "waiting"
    ("Stop", NEXT_MSG, [], WAITING),
    ("Stop", NEXT_MSG, [DONE_SHELL, dict(AGENT, status="failed")], WAITING),
    ("Notification", NEXT_MSG, [SHELL], WAITING),
    # close-session's line still wins
    ("Stop", CLOSE_LINE, [SHELL], CLOSED),
]
for event, msg, tasks, want in TASK_CASES:
    with tempfile.TemporaryDirectory() as home:
        got = run("set", event, msg, home, tasks)
    ok = got == want
    fails += not ok
    print(("ok   " if ok else "FAIL ") + f"{event} with {len(tasks)} task(s) "
          f"{[t.get('status') for t in tasks]}: {msg[-30:]!r} -> waiting={got[0]} "
          f"working={got[1]} closed={got[2]}")

EXTRA = len(TASK_CASES)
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
