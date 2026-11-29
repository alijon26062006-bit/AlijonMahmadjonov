# Claude Code — verified facts used in the book

Checked against the official docs at https://code.claude.com/docs/en/ on 2026-11-29
(quickstart, setup, cli-reference, commands, interactive-mode, permissions, permission-modes,
settings, memory, checkpointing, model-config, costs, sessions, sub-agents, skills, hooks, mcp,
best-practices, common-workflows). Re-check before a new edition: features change quickly.

## Install / auth / update
- Native installer (recommended): macOS/Linux/WSL `curl -fsSL https://claude.ai/install.sh | bash`;
  Windows PowerShell `irm https://claude.ai/install.ps1 | iex`.
- Also: Homebrew `brew install --cask claude-code`, WinGet `winget install Anthropic.ClaudeCode`,
  npm `npm install -g @anthropic-ai/claude-code@latest` (Node.js 22+, no sudo).
- Requirements: macOS 13+, Windows 10 1809+, Ubuntu 20.04+/Debian 10+, 4 GB RAM, internet.
  Git for Windows recommended on Windows.
- Account: paid Claude plan (Pro/Max/Team/Enterprise…) or Claude Console (API). Free plan not included.
  `/login`, `/logout`; CLI `claude auth login|logout|status`.
- `claude --version` (`-v`); `claude doctor` (read-only diagnostics); `/doctor` in session.
- `claude update`; native install auto-updates; Homebrew/WinGet don't by default.

## Sessions
- `claude`, `claude "query"`, `claude -p "query"` (non-interactive), `claude -c`/`--continue`,
  `claude -r`/`--resume [id|name]`, `/resume`, `/rename`.
- Exit: `/exit` (`/quit`), Ctrl+D twice, Ctrl+C twice when idle.
- `/clear` (`/reset`, `/new`), `/compact [focus instructions]`, `/export [file]`.
- `/rewind` (`/checkpoint`, `/undo`) or Esc Esc on empty prompt: restore code and/or conversation.
  Bash-made changes are NOT tracked; not a replacement for Git.

## Commands (exist)
/help /init /memory /model /permissions /config /status /usage (alias /cost, /stats) /context
/review (= /code-review) /security-review /mcp /agents /hooks /add-dir /login /logout /bug /feedback
/ide /terminal-setup /statusline /plugin /install-github-app /doctor /rewind /resume /export /exit
/clear /compact /plan /effort /diff /tasks /skills /rename
Removed / not found: /vim (removed), /pr-comments (removed), /todos (not found),
"#" quick-memory shortcut (not documented), plain "think" keyword (only `ultrathink` documented).

## Permission modes
default (manual), acceptEdits, plan, auto, dontAsk, bypassPermissions.
Shift+Tab cycles default → acceptEdits → plan (+ optional modes). `--permission-mode <mode>`.
Recent versions start interactive sessions in `auto` by default; `-p` starts in `default`.
`--dangerously-skip-permissions` = bypassPermissions: only in isolated containers/VMs.
Rules: `"permissions": {"allow": ["Bash(npm run test *)"], "deny": ["Read(./.env)", "Read(./secrets/**)"]}`.
Deny always wins. Files (high→low): managed, CLI `--settings`, .claude/settings.local.json,
.claude/settings.json, ~/.claude/settings.json. `/status` shows loaded sources.

## Plan mode
Shift+Tab to "plan mode on", `/plan [description]`, or `claude --permission-mode plan`.
Reads/explores, no source edits until plan approved. Ctrl+G opens plan in editor.

## Memory
./CLAUDE.md or ./.claude/CLAUDE.md (project, commit it), ~/.claude/CLAUDE.md (personal, all
projects), ./CLAUDE.local.md (personal per project, git-ignore). `@path/to/file` imports.
`/init` creates starter; `/memory` edits. Keep < ~200 lines, concrete verifiable rules.
CLAUDE.md is context, not enforcement — enforce with hooks/permission rules.

## Input
`@file` / `@dir` mentions; paste or drag images (Ctrl+V; Alt+V on Windows); `!` shell mode;
Esc interrupts; Ctrl+R history search; Ctrl+G edit prompt in editor; `\`+Enter newline;
`ultrathink` for deeper reasoning on one turn.

## Models & cost
`/model [alias]`, `--model`. Aliases: default, opus, sonnet, haiku, opusplan, fable, sonnet[1m], opus[1m].
`/effort` sets effort level. `/usage` shows usage (API: tokens + est. cost; subscriptions: plan limits).
`/context` shows what fills the context window.
Cost tips (costs.md): /clear between tasks, /compact with focus, small CLAUDE.md, right model
(Sonnet for most coding, Opus for hard reasoning, Haiku for simple subagents), lower /effort,
disable unused MCP servers, specific prompts, plan first, delegate verbose work to subagents.

## Extensibility
Subagents: .claude/agents/*.md (frontmatter name, description, tools, model).
Skills: .claude/skills/<name>/SKILL.md (custom commands in .claude/commands/*.md still work); $ARGUMENTS.
Hooks: PreToolUse, PostToolUse, UserPromptSubmit, Stop, SessionStart…; `/hooks` to view.
MCP: `claude mcp add --transport http <name> <url>`; `/mcp`; `claude mcp list`; `.mcp.json` for project.
Figma: no official Figma setup page in Claude Code docs — use Figma's own MCP docs.

## Git
Claude can commit, branch and open PRs (`gh pr create`) on request. `/install-github-app`.
`/security-review` reviews branch changes; `/review` (= `/code-review`).

## Best practices (best-practices.md)
Specific prompts; tell Claude what it can't see; short CLAUDE.md; give Claude a check to run and
ask for evidence; paste screenshots; plan mode for reviewable changes; subagents for research;
course-correct early with Esc; after two failed corrections → /clear + better prompt;
/clear between unrelated tasks.

## Additional verified details (same doc check, used in chapters 2, 5, 9–11, 14)
- `auto` mode: a classifier reviews actions. `dontAsk`: anything that would prompt is denied (not in the Shift+Tab cycle).
- Plan approval prompt offers: "Yes, and use auto mode", "Yes, manually approve edits", "No, keep planning".
  Shift+Tab at the approval prompt approves the plan — press Esc first to just leave. Ctrl+G edits the plan.
- bypassPermissions: docs say only in isolated containers, VMs or dev containers without internet access.
- `/init` on an existing CLAUDE.md suggests improvements instead of overwriting.
- `/install-github-app` installs the Claude GitHub App and optional GitHub Actions setup.
- costs.md: prefer CLI tools (gh, aws) over MCP where possible; a "Compact instructions" section in CLAUDE.md
  is suggested; model aliases track the latest recommended version; `opusplan` = Opus in plan mode, Sonnet for execution.
- `/context` shows a context-window grid. Double Esc opens rewind only when the prompt is empty.
- Image paste: Ctrl+V (Alt+V on Windows/WSL; Cmd+V in iTerm2), drag-and-drop, or a file path.
