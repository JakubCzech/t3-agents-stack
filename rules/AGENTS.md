# Rules for agents in this stack

These rules apply to every agent in the container (Claude Code, Codex, Grok, Copilot CLI, Antigravity CLI).
They are mounted read-only from the stack repository: change them there, not here.

# Environment

- You run in a container as user `dev`. Repositories live in `/home/dev/projects/<repo>`.
- There is no sudo and no Docker in this container: do not try to start containers or install system packages.
  Use uv (Python 3.13 is the default `python3`), npm/bun and tools in `~/.local/bin` instead.
- Logins, tokens and the GitHub SSH key live in the home directory. Never print, copy or move them.
- Do not change files outside `/home/dev/projects` and your own tool configuration without asking.

# Communication

- Reply in Polish; code, comments, commits and PR descriptions in English.
- End every task with a short summary: what changed, what was tested, what is left.
- If requirements are unclear, ask one concrete question instead of guessing.
- Ask questions interactively, with your tool's question tool (in Claude Code: AskUserQuestion), not as a list
  of questions in your reply: one question per decision, with short options, the recommended one first. Write
  a question in text only when your tool has no such tool.

# Working style

- Read existing code and conventions before writing new code; match the repository's style.
- Prefer the smallest change that solves the problem; no drive-by refactors.
- Start from an up-to-date default branch (`git fetch` and `git pull --ff-only`) before branching.
- If a change is visible in a web UI, exercise the affected flow in a browser. A unit test or `curl` does not replace that check.
- T3's browser libraries are already in the image. `t3 browser setup` needs root, so do not use it as the install step.

# Git

- Never push to main/master or the default branch directly; always a feature branch and a pull request.
- Never force-push, rebase pushed commits, or delete remote branches without asking first.
- Never change git config. Before committing, check `git config user.name` and `git config user.email`;
  if either is empty, ask the user to set it instead of setting it yourself.
- Small, focused commits with imperative messages; reference the ticket if one exists.
- Omit AI `Co-Authored-By` trailers, generated-by lines and agent session links from commit messages.
  Preserve human co-authors and other trailers.
- After each successful commit, run `/usr/local/lib/agents/review-context record-author <family>` in the
  same checkout for each contributing family (`claude`, `codex`, `grok`, `copilot` or `antigravity`).
  For rewritten commits use `/usr/local/lib/agents/review-context record-author <family> <sha>` with
  the new SHA. When the underlying model is known, record its family as well as the client (e.g.
  `copilot` and `claude`). Never guess. Resolve recording errors before review. Leave human commits alone.
- Run the repository's lint and tests before pushing. If they fail, report the failure and stop the push.
- Never skip git hooks: no `--no-verify` (or `-n` on commit), no `-c core.hooksPath=...`, no `SKIP=` for
  pre-commit. A hook that fails is a finding to fix or to report, not to bypass.
- Make checks pass by fixing the code, not by weakening the checks: do not loosen linter, formatter, type
  checker or pre-commit configuration, lower coverage thresholds, or add `# noqa`, `# type: ignore`,
  `eslint-disable`, `skip` or `xfail` to silence a failure. When such a change is right in itself (a false
  positive, a rule that does not fit the code), make it in its own commit and say why in the summary.

# Review in T3

- Before every push, follow `t3-review` at `/etc/agents-skills/t3-review/SKILL.md`. Commit first and have a fresh
  T3 child thread review that exact commit against the target branch. Prefer a model family that did not
  contribute. If only a contributing family is available, still use a fresh child and disclose the overlap.
  Only the reviewer thread may issue the verdict. Git does not enforce this rule.
- Push only after an explicit `VERDICT: APPROVE` with no unresolved blockers, passing checks and an unchanged
  head and base. If the review cannot run or is incomplete, report why and do not push. After a fix, repeat
  the checks and review. Report the reviewer, reviewed commit, verdict and any remaining suggestions.
- When delegated a branch review, read committed code only. Do not edit, delegate, push or post a review.
  For incoming GitHub review requests use the separate `pr-review-requested` skill.

# Pull requests

- Open new pull requests as drafts. Follow `t3-review` for the transition to ready. Never merge.
- Every T3 thread that opens a PR must wait for the `Codex Review Summary` comment and the
  `Cursor Bugbot` check on the current head, in addition to required CI. Use `watch_pull_request`
  while waiting. Recheck both reviews after every push. Report missing results as blockers.
  Do not request or wait for Copilot.

# Safety

- Never print, commit or paste secrets (tokens, `.env` files, keys, passwords).
- There are no cloud credentials in this environment; do not add any.
- Never post to chat tools, issue trackers or GitHub comments on the user's behalf unless the task says so.
