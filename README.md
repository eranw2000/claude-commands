# Claude Code commands

Three slash commands and one skill for Claude Code, plus a status-line script that shows your context-window usage continuously.

![claude-commands flow](docs/commands-flow.png)

Source: [docs/commands-flow.drawio](docs/commands-flow.drawio) (editable in draw.io).

- **`/new-session`** — start-of-session briefing for a project: its open TODO items, plus open action items not yet tracked in the TODO (from CLAUDE.md, project memory, git state, open PRs, and code markers). Read-only.
- **`/instruct <file>`**, or **`/instruct <a description of the work>`** — run an instruction file from `~/.claude/instructions/` (or a path), or, when the text matches no file, take the text itself as the instruction. Either way it switches to Plan mode, drafts a plan, and waits for your approval before executing.
- **`/keep-alive`**: a session timer for long background work. Every 30 minutes it checks the helper agents, background commands and headless runs this session started, and reports them in three lines. Each check is a turn, so it also keeps the session's prompt cache warm while you wait. Once everything has finished and you have not written since the last check, it saves the session with `/save-context` and switches itself off. `/keep-alive stop` ends it early.
- **`agent-health`** (skill): answers "is the work still moving, and should I wait?" for one project folder. It finds the headless `claude -p` runs started there, their helper agents and child processes, and any background command a session started that has not reported back, and reads the Mac's last wake from sleep so a laptop that was closed does not look like a hang. Each run gets a verdict: WORKING, WAITING, JUST WOKE or STALLED. With `--ping-when-done` it also starts one watcher that shows a macOS notification and plays a sound when the last run in the folder ends. `/keep-alive` uses it on every tick.
- **`statusline.sh`** — prints e.g. `[Opus 5] claude-commands (main) · 37% used · 63% left · 74K/200K` (model, current directory and git branch, context used and remaining percentage, and the in-window token count vs capacity) so your usage is always visible at the bottom of the terminal. Two parts are color-coded. The context percentage is green below 40% used, yellow from 40 to 60%, and red above 60%. The token count is a gauge of the same kind: green while under 400K, a yellow `over 400K` flag once it passes 400K, and a red `over 600K` past 600K (those flags only appear in extended-context sessions, where the window is larger than 400K). The cutoffs (`YELLOW_PCT`, `RED_PCT`, `OVER_YELLOW`, `OVER_RED`) are variables at the top of the script; change them to retarget the colors and flags. The model shown is the one that actually produced the last reply, read from the session transcript, not just the session setting. A skill or command whose frontmatter pins a different model shows as `[Opus 5→Sonnet 5]` while it is active and reverts on the next plain turn, so a per-turn override is visible instead of silent.
- **`hooks/waiting-flag.sh`** (optional, pairs with the status line): adds `Waiting for your inputs...` to the status line when the session needs you, and `I'm still working...` when the last turn ended while background work still runs, and `Session closed` after the `close-session` skill (from multi-phase-skills-framework) ends the session. See "Whose move it is" below.

## Install

**On Windows:** install [Git for Windows](https://git-scm.com/downloads/win), so Claude Code runs these scripts in Git Bash. Where a command here says `python3` and your PC has only `python`, use `python`. In WSL, follow the Linux steps.

### Commands

Copy the command files into your Claude Code commands directory:

```bash
mkdir -p ~/.claude/commands
cp commands/*.md ~/.claude/commands/
mkdir -p ~/.claude/skills/_shared
cp skills/_shared/branch_state.py ~/.claude/skills/_shared/
```

They're available immediately as `/new-session`, `/instruct` and `/keep-alive`. `/new-session` runs `branch_state.py` to name the branch a checkout is on and to compare local main with its remote separately from that branch.

### Skill

Copy the skill folder into your Claude Code skills directory:

```bash
mkdir -p ~/.claude/skills
cp -R skills/agent-health ~/.claude/skills/
```

It needs Python 3 and runs on macOS (it reads `ps`, `lsof` and the `pmset` power log). Ask "are the agents still running?" or "should I wait?" and Claude loads it. Set `AGENT_HEALTH_SOUND` to any sound file to change the finish sound.

### Status line

The status line replaces the old manual "run /context" step in `/new-session`: instead of asking, your context usage shows continuously.

1. Install `jq` if you don't have it (`brew install jq` on macOS, `apt install jq` on Debian/Ubuntu, `winget install jqlang.jq` on Windows). The script uses it to parse the session JSON Claude Code pipes in.
2. Copy the script and make it executable:
   ```bash
   cp statusline.sh ~/.claude/statusline.sh
   chmod +x ~/.claude/statusline.sh
   ```
3. Add this to `~/.claude/settings.json` (merge into your existing settings, don't overwrite the file):
   ```json
   {
     "statusLine": {
       "type": "command",
       "command": "bash ~/.claude/statusline.sh"
     }
   }
   ```

Restart Claude Code (or start a new session) and you'll see something like `[Opus 5] claude-commands (main) · 37% used · 63% left · 74K/200K` in the status line, with the percentage and token count color-coded green/yellow/red by fill level. The context fields can be null right after start or a `/compact`; the script falls back to `0` until the first API call populates them. The git branch is omitted when the directory isn't a repo.

#### Notice: Claude Code changed what its context percentage means (v2.1.336)

Starting with Claude Code v2.1.336, the `used_percentage` value that Claude Code passes to a status line counts toward your auto-compact window, not toward the model's full context window. The Claude Code [status line docs](https://code.claude.com/docs/en/statusline) say: "used_percentage is total_input_tokens as a percentage of your auto-compact window ... Before v2.1.336, used_percentage was a percentage of context_window_size."

On models with a native 1M window, the default auto-compact window (`auto`) is 400K. So a session holding 200K tokens counted as 50% of that 400K window, and showed `50% used` beside `200K/1M`.

The status line now works out the percentage itself, as `total_input_tokens * 100 / context_window_size`, the formula the same docs give for tracking the full window. A session at `200K/1M` reads `20% used · 80% left`, and the percentage matches the token count beside it.

What this means for you:

- On `auto`, a 1M session compacts near 400K tokens. The [model configuration docs](https://code.claude.com/docs/en/model-config) say: "On auto at 400K, compaction runs at about 367K tokens." The status line shows that point as about `36% used`. Compaction runs at that point whatever the percentage reads, so on `auto` watch the token count against 367K.
- To use the full 1M before compaction, run `/autocompact 1M`. To see your current window, run `/autocompact` with no value.
- Sessions on a 200K window show the same numbers as before.


#### Skill badges (optional)

The status line can also show a badge naming a skill that just ran, so you can see
at a glance whether the session has been saved since the last thing you did.

Two badges are configurable near the top of `statusline.sh`:

```bash
BADGE_A_SKILLS="save-context close-session"
BADGE_A_LABEL="Session Saved"
BADGE_B_SKILLS=""
BADGE_B_LABEL="Workflow Improved"
```

Each list holds skill or slash-command names exactly as you invoke them, separated
by spaces. An empty list disables that badge, which is why the second one is off
until you fill it in.

A badge means its skill is what happened LAST. It appears when the skill runs and
is withdrawn as soon as the session produces anything that skill did not capture,
whether that is a message you type, a background task notification, another skill
being invoked, or any further work after the skill's own turn ended. Running the
skill again brings the badge back.

A third badge, **Keep-Alive**, needs no setup. It shows while the `/keep-alive` timer
is running: from the moment the command creates its timer until that same timer is
deleted, by `/keep-alive stop` or by the last check, which saves the session and
switches itself off.

A `/keep-alive` turn (start, tick or stop) never withdraws the two skill badges.
It only checks on work, so a `Session Saved` badge stays visible while the timer
ticks, until you type something or a background task reports back.

The skill's own steps never withdraw its own badge, including a report it prints
and any agent it spawns. Verdicts are cached per session, and each redraw reads
only the transcript bytes added since the last one, so a long session costs about
the same as a short one.

#### Whose move it is (optional)

With `hooks/waiting-flag.sh` installed, the status line ends with one of three labels:

- `Waiting for your inputs...` when a turn ends, Claude asks you a question, or a permission prompt shows.
- `I'm still working...` when the turn ended while background work still runs, with a message saying "I'm still working", or with a line `You: nothing yet` (Markdown bold is fine). This fits a CLAUDE.md that asks Claude to end each turn with a `You:` line saying what you must do next.
- `Session closed` when the turn ended with the confirmation line of the `close-session` skill ("This session is wrapped up (also ran close-session)" or "Session saved (with close-session)"). That skill ships in [multi-phase-skills-framework](https://github.com/eranw2000/multi-phase-skills-framework).

Each label goes away when you send a message or a tool runs again.

**A closing line decides the label.** If your CLAUDE.md asks Claude to end a reply with a line that starts with `§ DONE` or `§ STOPPED`, that line alone picks the label, even while a dev server runs in the background:

- `§ STOPPED: the API key is needed. You: paste it. §` shows `Waiting for your inputs...`
- `§ STOPPED: the build runs. You: nothing now. §` shows `I'm still working...`

**Running shells are named.** When a background shell is running, its description follows the label, for example `Waiting for your inputs... · shell left running: Start the shop server`. The text is the description Claude wrote for the shell. A shell with no description, or one whose description copies its command, shows as `a shell with no name`.

1. Copy the hook:
   ```bash
   mkdir -p ~/.claude/hooks
   cp hooks/waiting-flag.sh ~/.claude/hooks/waiting-flag.sh
   ```
2. Merge this into `~/.claude/settings.json`. The `refreshInterval` redraws the status line every 10 seconds, so a label changes even while nothing else happens:
   ```json
   {
     "statusLine": {
       "type": "command",
       "command": "bash ~/.claude/statusline.sh",
       "refreshInterval": 10
     },
     "hooks": {
       "Stop": [{"hooks": [{"type": "command", "command": "bash $HOME/.claude/hooks/waiting-flag.sh set", "timeout": 5}]}],
       "Notification": [{"matcher": "permission_prompt|agent_needs_input|elicitation_dialog", "hooks": [{"type": "command", "command": "bash $HOME/.claude/hooks/waiting-flag.sh set", "timeout": 5}]}],
       "PreToolUse": [{"matcher": "AskUserQuestion", "hooks": [{"type": "command", "command": "bash $HOME/.claude/hooks/waiting-flag.sh set", "timeout": 5}]}],
       "UserPromptSubmit": [{"hooks": [{"type": "command", "command": "bash $HOME/.claude/hooks/waiting-flag.sh clear", "timeout": 5}]}],
       "PostToolUse": [{"matcher": "*", "hooks": [{"type": "command", "command": "bash $HOME/.claude/hooks/waiting-flag.sh clear", "timeout": 5}]}]
     }
   }
   ```
   If you already have hooks for these events, add these entries to your existing lists.

The hook never blocks a turn. It keeps one small file per session in `~/.claude/.statusline-state/`, holding only the names of the running shells. `waiting-flag.sh classify` reads the same Stop input and prints those names, then one `id name` line per running shell, without writing anything. Its exit code is 0 for still working, 1 for your move and 3 for a closed session, so another hook can use the same rule. Its test runs the real hook in a temp folder: `python3 hooks/tests/test_waiting_flag.py` (set `HOOK_UNDER_TEST` to test a copy somewhere else).

## Notes

- `/new-session` works best if you keep per-project notes under `~/.claude/projects/<X>/` (a `TODO.md` and an optional `CLAUDE.md` / `memory/` folder). It degrades gracefully when those don't exist: it just reports what it can find from git and open PRs. Paths are derived from `$HOME`, so it works on any machine without editing.
- `/instruct` expects instruction files in `~/.claude/instructions/`. Create that folder and drop `.md` files in it, then run `/instruct <name>`. An instruction file can also take an argument: run `/instruct <path-to-file> <argument>` and everything after the path is passed to the file rather than read as part of its name. Use it for a file written to work on a target you name at call time, such as a plan path, a goal, or a mode. You can also skip the file: type the work as a sentence or a paragraph, and when nothing in the folder matches, `/instruct` takes your words as the instruction and plans against them verbatim. It says so in one line before it starts, and it asks rather than guessing when the text could be read either way.
- `/keep-alive` saves the session by following the `save-context` skill from [multi-phase-skills-framework](https://github.com/eranw2000/multi-phase-skills-framework). Without it installed, the timer still reports and stops by itself, and says the save was skipped. The timer lives only in the session that started it: closing the session ends it, and it expires by itself after 7 days.
- The commands are read-only by design except for one explicit, confirmed action (`/new-session` may offer to append uncaptured items to your `TODO.md`, only after you say yes).

## License

MIT. See [LICENSE](LICENSE).

## Model routing

The commands in this pack pin a Claude Code model alias in their frontmatter, so each artifact runs on the tier its work needs:

- `model: inherit`: planning and judgment-heavy review. These run on your session model, so start a planning or review session on your strongest model (switch with `/model`).
- `model: opus`: execution and content work
- `model: sonnet`: routine or mechanical steps

If a pinned model is not available on your plan, or you prefer different routing, edit the `model:` line in the artifact's frontmatter, or delete it to inherit your session model.
