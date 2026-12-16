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
import time
from concurrent.futures import ThreadPoolExecutor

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

# Background work in flight, with no closing line: the Stop input's background_tasks list
# decides. Shapes follow the docs' example entry (id, type, status, command).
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

# An explicit end line wins over a shell left running, and the flag file names the shell.
def note(home, kind):
    p = os.path.join(home, ".claude", ".statusline-state", kind + "-" + SID)
    return open(p, encoding="utf-8").read() if os.path.exists(p) else None


# The shape of a real Stop input's entry: id, type, status, description, command. When Claude
# gives no description, Claude Code puts the command itself in that field.
CMD = "cd /srv/demo/shop && python manage.py runserver 8751"
RUNSERVER = {"id": "b9", "type": "shell", "status": "running",
             "description": "Start the shop server", "command": CMD}
UNNAMED = "a shell with no name"
# an invented login inside a command, joined here so no scanner reads it as a real one
LOGIN = "curl -u demo:" + "samplepass https"
STILL = "You: nothing yet, I'm still working."


def end(word, text):
    return "**" + SECT + " " + word + ": " + text + " " + SECT + "**"


STOPPED_MSG = "result: the shop page is built.\n\n" + end(
    "STOPPED", "the session is nearly full. You: open a fresh session.")
END_CASES = [
    # (message, tasks, wanted flags, wanted flag-file text)
    # RULE 1: the closing line decides alone, from its own `You:` part
    (STOPPED_MSG, [RUNSERVER], WAITING, "Start the shop server"),
    (STOPPED_MSG, [], WAITING, ""),
    (STOPPED_MSG, [dict(RUNSERVER, status="killed")], WAITING, ""),
    (end("DONE", "shipped. You: your turn."), [RUNSERVER, AGENT], WAITING,
     "Start the shop server"),
    (end("STOPPED", "the spell check runs. You: nothing now; I'll report."), [], WORKING, ""),
    (end("STOPPED", "the build runs. You: nothing needed."), [SHELL], WORKING, "long run"),
    (end("DONE", "part one. You: nothing yet, I'm still working."), [AGENT], WORKING, ""),
    (end("STOPPED", "the build runs. You: __nothing now__."), [SHELL], WORKING, "long run"),
    (end("STOPPED", "the build runs. __You:__ nothing now."), [SHELL], WORKING, "long run"),
    # ... so a line ABOVE it never wins, however close it is
    (STILL + "\n\n" + end("STOPPED", "saved. You: say continue."), [RUNSERVER], WAITING,
     "Start the shop server"),
    ("The label read \"" + STILL + "\"\n" + end("DONE", "fixed. You: your turn."), [], WAITING,
     ""),
    (end("STOPPED", "I'm still working on the list but the key is missing. You: paste it."),
     [], WAITING, ""),
    (end("DONE", "nothing else changed. You: your turn."), [], WAITING, ""),
    (end("STOPPED", "a key is missing. You: paste it; nothing runs until then."), [], WAITING, ""),
    # ... wherever it sits: options, a command or the state lines may follow it
    (end("DONE", "the page is ready. You: your turn, pick one.") + "\n\n1. Ship it\n2. Wait\n"
     "3. Stop\n\n```sh\nls\n```", [RUNSERVER], WAITING, "Start the shop server"),
    (end("STOPPED", "the build runs. You: nothing now.") + "\nA.\nB.\nC.\nD.", [], WORKING, ""),
    # ... and with two of them, the last one
    (end("STOPPED", "part one runs. You: nothing yet.") + "\n\n" +
     end("DONE", "all shipped. You: your turn."), [RUNSERVER], WAITING, "Start the shop server"),
    (end("DONE", "part one. You: your turn.") + "\n\n" +
     end("STOPPED", "part two runs. You: nothing yet."), [], WORKING, ""),
    # ... read from its last `You:`, so a quoted one before it does not count
    (end("STOPPED", "fixed the 'You: nothing yet' label. You: approve it."), [RUNSERVER],
     WAITING, "Start the shop server"),
    # ... and a mention of the marker is not a closing line
    ("I will print " + SECT + " DONE when the run ends.\nNext: I read the results.", [SHELL],
     WORKING, "long run"),
    ("```\nresult: 2 of 5\nfailed: 3\n```", [SHELL], WORKING, "long run"),
    # with no closing line the old rule stands
    ("**You:** nothing needed.", [], WAITING, ""),
    ("**You:** nothing yet, I'm still working.\n\nA.\n\nB.\n\nC.", [], WORKING, ""),
    ("Next: I read the result: of the run.", [SHELL], WORKING, "long run"),
    # RULE 2: a shell is shown by its description, never by its command
    (STOPPED_MSG, [dict(RUNSERVER, description=CMD)], WAITING, UNNAMED),
    (STOPPED_MSG, [dict(RUNSERVER, description=CMD[:30] + "...")], WAITING, UNNAMED),
    (STOPPED_MSG, [dict(RUNSERVER, description="")], WAITING, UNNAMED),
    (STOPPED_MSG, [{"id": "b9", "type": "shell", "status": "running"}], WAITING, UNNAMED),
    (STOPPED_MSG, [dict(RUNSERVER, command=LOGIN + "://example.com",
                        description=LOGIN + "://example.com")],
     WAITING, UNNAMED),
    (STOPPED_MSG, [dict(RUNSERVER, description="Run: `" + CMD + "` (background)")], WAITING,
     UNNAMED),
    (STOPPED_MSG, [dict(RUNSERVER, description=CMD[:30] + chr(0x2026))], WAITING, UNNAMED),
    (STOPPED_MSG, [dict(RUNSERVER, description=CMD.replace("&&", "'&&'"))], WAITING, UNNAMED),
    (STOPPED_MSG, [dict(RUNSERVER, command="")], WAITING, UNNAMED),
    # a label in front AND the end cut off: neither text holds the other
    (STOPPED_MSG, [dict(RUNSERVER, command=LOGIN + "://example.com/updates",
                        description="Run: " + LOGIN + chr(0x2026))],
     WAITING, UNNAMED),
    # a few shared words are no copy: the description stays
    (STOPPED_MSG, [dict(RUNSERVER, description="Runserver 8751 for the shop")], WAITING,
     "Runserver 8751 for the shop"),
    (STOPPED_MSG, [dict(RUNSERVER, command="cd /x\npython a.py", description="cd /x\npython a.py")],
     WAITING, UNNAMED),
    (STOPPED_MSG, [dict(RUNSERVER, description="Watch" + chr(27) + "[2J the log")], WAITING,
     "Watch2J the log"),
    (STOPPED_MSG, [dict(RUNSERVER, description="Run the very long nightly check of every page")],
     WAITING, "Run the very long nightly check of every..."),
    (STOPPED_MSG, [dict(RUNSERVER, id="s1", description="First"),
                   dict(RUNSERVER, id="s2", description="Second"),
                   dict(RUNSERVER, id="s3", description="Third")], WAITING,
     "First, Second +1 more"),
    # only a RUNNING shell is named: not a helper, a monitor, or one that has not started
    (STOPPED_MSG, [dict(RUNSERVER, status="pending")], WAITING, ""),
    (NEXT_MSG, [dict(RUNSERVER, status="pending")], WORKING, ""),
    (NEXT_MSG, [AGENT, dict(RUNSERVER, type="monitor")], WORKING, ""),
]


CALL_SECONDS = []


def classify(msg, tasks, home):
    data = {"session_id": SID, "hook_event_name": "Stop", "last_assistant_message": msg,
            "background_tasks": tasks}
    began = time.monotonic()
    r = subprocess.run([BASH, HOOK, "classify"], input=json.dumps(data), text=True,
                       env=dict(os.environ, HOME=home), capture_output=True, timeout=30)
    CALL_SECONDS.append(time.monotonic() - began)
    return {0: WORKING, 1: WAITING, 3: CLOSED}.get(r.returncode), r.stdout.split("\n")[0]


def classify_case(case):
    with tempfile.TemporaryDirectory() as home:
        return classify(case[0], case[1], home), os.listdir(home)


def set_case(case):
    msg, tasks, want, _ = case
    with tempfile.TemporaryDirectory() as home:
        got = run("set", "Stop", msg, home, tasks)
        return got, note(home, "waiting" if want == WAITING else "working")


# Each case has its own home folder, so they run side by side: starting a shell is slow on
# Windows. Results come back in the order of the cases.
CLASSIFY_CASES = END_CASES + [(CLOSE_LINE, [SHELL], CLOSED, "")]
with ThreadPoolExecutor(8) as pool:
    classified = list(pool.map(classify_case, CLASSIFY_CASES))
    recorded = list(pool.map(set_case, END_CASES))

# `classify` gives the same state and names as `set`
for (msg, tasks, want, want_note), (got, wrote) in zip(CLASSIFY_CASES, classified):
    ok = got == (want, want_note) and not wrote
    fails += not ok
    EXTRA += 1
    print(("ok   " if ok else "FAIL ") + f"classify agrees {msg[-40:]!r}: {got} wrote={wrote}")

for (msg, tasks, want, want_note), (got, got_note) in zip(END_CASES, recorded):
    ok = got == want and got_note == want_note
    fails += not ok
    EXTRA += 1
    print(("ok   " if ok else "FAIL ") + f"end-line case {msg[:30]!r} with "
          f"{[t.get('command', t.get('type')) for t in tasks]} -> waiting={got[0]} "
          f"working={got[1]} note={got_note!r} (want {want_note!r})")

# the status line draws the note beside the badge
STATUSLINE = os.environ.get("STATUSLINE_UNDER_TEST", os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(HOOK))), "statusline.sh"))
for msg, tasks, want_text in [
        (STOPPED_MSG, [RUNSERVER], "Waiting for your inputs... · shell left running: Start the shop server"),
        ("**You:** nothing yet.", [RUNSERVER], "I'm still working... · shell running: Start the shop server"),
        (STOPPED_MSG, [], "Waiting for your inputs..."),
]:
    with tempfile.TemporaryDirectory() as home:
        run("set", "Stop", msg, home, tasks)
        tp = os.path.join(home, SID + ".jsonl")
        open(tp, "w").close()
        data = {"session_id": SID, "transcript_path": tp, "model": {"display_name": "Opus"},
                "workspace": {"current_dir": home}, "cwd": home}
        out = subprocess.run([BASH, STATUSLINE], input=json.dumps(data), encoding="utf-8",
                             env=dict(os.environ, HOME=home), capture_output=True,
                             timeout=60).stdout
    import re
    plain = re.sub(r"\x1b\[[0-9;]*m", "", out).rstrip("\n")
    ok = plain.endswith(want_text)
    fails += not ok
    EXTRA += 1
    print(("ok   " if ok else "FAIL ") + f"status line ends {want_text!r}: got ...{plain[-70:]!r}")

print(f"slowest of {len(CALL_SECONDS)} timed hook calls, 8 at once: {max(CALL_SECONDS):.1f} s")
print(f"{len(CASES) + EXTRA - fails}/{len(CASES) + EXTRA} passed")
sys.exit(1 if fails else 0)
