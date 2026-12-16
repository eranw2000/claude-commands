#!/bin/bash
# The "waiting for your inputs..." flag that statusline.sh shows, so you can tell
# whether a session is waiting for you or still working.
#
#   waiting-flag.sh set     Stop, Notification (permission / needs input), PreToolUse AskUserQuestion
#   waiting-flag.sh clear   UserPromptSubmit, PostToolUse (any tool: work has started again)
#   waiting-flag.sh classify  read only: prints the label, then "id name" per shell; exits 0/1/3 as "set" decides
#
# On Stop only: when the turn's final message says "I'm still working", or has a line
# "You: nothing yet" (useful if your CLAUDE.md asks Claude to end each turn with a `You:`
# line saying what you must do), the "working" flag is set instead, and the status line
# shows "I'm still working...". The text comes from the Stop input's
# last_assistant_message: "The `last_assistant_message` field contains the text content of
# Claude's final response, so hooks can access it without parsing the transcript file."
# (https://code.claude.com/docs/en/hooks.md, Stop input).
# A closing line (section sign + DONE or STOPPED) decides alone, from its own `You:` part.
# With none, work in flight in the Stop input's `background_tasks` list (a shell, a helper
# agent, a monitor) also sets "working". Either flag file names the shells still running, by
# the description written for each one, never by its command.
#
# One file per session, named after the session id, beside the status line's own state. It is
# empty, or holds one line naming the shells still running (only letters, digits, spaces and
# ._:=+,@%/- survive, so nothing the status line prints can carry a terminal escape).
# Never blocks and never prints: a hook that fails here must not get in the way of a turn.
mode="$1"
input=$(cat)
sid=$(printf '%s' "$input" | sed -n 's/.*"session_id"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' | head -1)
case "$sid" in ''|*[!A-Za-z0-9-]*) exit 0 ;; esac
dir="$HOME/.claude/.statusline-state"
flag="$dir/waiting-$sid"
work="$dir/working-$sid"
closed="$dir/closed-$sid"
# Exit 3 for a Stop whose final message is close-session's own confirmation line ("This
# session is wrapped up (also ran close-session)", or "Session saved (with close-session)"):
# the session is closed, so nobody is waiting, and the status line shows "Session closed".
turn_state() {
  # Exit 0 = still working, 1 = the person's move, 3 = closed (RULE 1 below). A `You:` line
  # saying "nothing yet" (Markdown bold allowed) counts as working: it is only used while
  # work still runs.
  # Any Python 3 on the PATH (Git Bash on Windows often has only `python`).
  py=$(command -v python3 || command -v python || echo /usr/bin/python3)
  printf '%s' "$input" | "$py" -c '
import json, re, sys
try:
    d = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace"), strict=False)
except Exception:
    sys.exit(1)
if d.get("hook_event_name") != "Stop":
    sys.exit(1)
msg = d.get("last_assistant_message") or ""
if re.search(r"\(also ran close-session\)|Session saved \(with close-session\)", msg, re.I):
    sys.exit(3)
# Background work still in flight (a shell, a helper agent, a monitor) wakes the session by
# itself. The docs: "The `background_tasks` and `session_crons` arrays let hooks distinguish
# "session is done" from "session is paused waiting for background work to wake it back up".
# Both arrays are present when the task registry is reachable and are empty when nothing is in
# flight or scheduled." An entry counts as in flight unless its status is a FINISHED word.
# Crons are left out on purpose: a /keep-alive timer is not work the turn is waiting on.
FINISHED = {"completed", "complete", "done", "finished", "failed", "killed", "stopped",
            "cancelled", "canceled", "error", "errored", "exited", "succeeded"}
tasks = d.get("background_tasks")
live = [t for t in (tasks if isinstance(tasks, list) else [])
        if isinstance(t, dict) and str(t.get("status") or "").lower() not in FINISHED]

# RULE 1: the closing line decides, alone. The closing line is the last line of the reply that
# STARTS with the section sign + DONE or STOPPED (Markdown marks allowed), wherever it sits:
# options or a command to copy often come below it. Its own `You:` part (the last one on that
# line) says whose move it is: "nothing ..." means still working, anything else means the
# person. No other line of the reply is read, and a running shell changes nothing.
# With no closing line: work in flight, "I am still working" or "You: nothing yet" anywhere
# means still working.
lines = [re.sub(r"[*_`]", "", ln).strip() for ln in msg.splitlines() if ln.strip()]
closing = [ln for ln in lines if re.match(chr(0xA7) + r"\s*(DONE|STOPPED)\b", ln)]
if closing:
    you = re.split(r"\bYou:", closing[-1], flags=re.I)
    working = len(you) > 1 and bool(re.match(r"\W*nothing\b", you[-1], re.I))
else:
    working = bool(live or re.search(r"\bI.m still working|\bYou:\W*nothing yet", msg, re.I))

# RULE 2: a running shell is known by its id and shown by the description written for it,
# NEVER by its command, which can hold a password. With no description Claude Code puts the
# command itself in that field (seen in a real Stop input), so a description that holds the
# command, is part of it, or copies COPIED letters and digits in a row from it, counts as none.
# Letters and digits only are compared, so quotes or a "..." at the end cannot hide a copy.
COPIED = 16
def flat(text):
    return re.sub(r"[^A-Za-z0-9]", "", text).lower()

def name(t):
    said = " ".join(str(t.get("description") or "").split())
    command = flat(str(t.get("command") or ""))
    words = flat(said)
    if words in command or command in words or any(
            words[i:i + COPIED] in command for i in range(len(words) - COPIED + 1)):
        return ""
    said = re.sub(r"[^A-Za-z0-9 ._:=+,@%/-]", "", said).strip()
    return said[:40].rstrip() + ("..." if len(said) > 40 else "")

shells = [t for t in live if str(t.get("type") or "").lower() == "shell"
          and str(t.get("status") or "").lower() == "running"]
names = [name(t) or "a shell with no name" for t in shells]
label = ", ".join(names[:2]) + (f" +{len(names) - 2} more" if len(names) > 2 else "")
ids = [re.sub(r"[^A-Za-z0-9_-]", "", str(t.get("id") or "")) or "unknown" for t in shells]
# Printed last, once everything is decided: line 1 the label, then one "id name" line per shell.
print("\n".join([label] + [i + " " + n for i, n in zip(ids, names)]))
sys.exit(0 if working else 1)
' 2>/dev/null
}
case "$mode" in
  set)
    mkdir -p "$dir" 2>/dev/null || exit 0
    shells=$(turn_state); rc=$?
    # Only the names go into the flag file (one line, maybe empty).
    shells=$(printf '%s\n' "$shells" | head -n 1 | tr -d '\r')
    rm -f "$flag" "$work" "$closed" 2>/dev/null
    case "$rc" in
      0) printf '%s' "$shells" > "$work" 2>/dev/null ;;
      3) : > "$closed" 2>/dev/null ;;
      *) printf '%s' "$shells" > "$flag" 2>/dev/null ;;
    esac ;;
  clear) rm -f "$flag" "$work" "$closed" 2>/dev/null ;;
  # Read only, writes nothing: line 1 the label, then one "id name" line per running
  # shell, and the exit status is the state "set" would record. For another hook that must
  # agree with this label, so the rule has one owner.
  classify) shells=$(turn_state); rc=$?
    printf '%s\n' "$shells" | tr -d '\r'
    exit "$rc" ;;
esac
exit 0
