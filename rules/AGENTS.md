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
- After each successful commit, run `pr-review record-author <family>` in the same checkout for each
  agent family that wrote the change (`claude`, `codex`, `grok`, `copilot` or `antigravity`). For example,
  `git commit -m "Fix the retry limit" && pr-review record-author codex`. Record rewritten commits under
  their new SHAs with `pr-review record-author <family> <sha>`.
- When a client such as Copilot uses a known Claude, OpenAI or Grok model, record both the client and
  the model family. For example, Copilot using Claude runs `pr-review record-author copilot` and
  `pr-review record-author claude`. Never guess the model. Report and resolve recording failures before
  review. If the command is missing, the server and client need an upgrade. Keep AI signatures out of commit messages.
- Before pushing, run the repository's lint and tests; if they fail, say so instead of pushing.
- The container runs `pr-review` before `git push` of the current branch. A push without `VERDICT: APPROVE` does not leave the container.
- Never skip git hooks: no `--no-verify` (or `-n` on commit), no `-c core.hooksPath=...`, no `SKIP=` for
  pre-commit. A hook that fails is a finding to fix or to report, not to bypass.
- Make checks pass by fixing the code, not by weakening the checks: do not loosen linter, formatter, type
  checker or pre-commit configuration, lower coverage thresholds, or add `# noqa`, `# type: ignore`,
  `eslint-disable`, `skip` or `xfail` to silence a failure. When such a change is right in itself (a false
  positive, a rule that does not fit the code), make it in its own commit and say why in the summary.

# Code review before pushing (pr-review)

- Before every push, commit your work and run `pr-review` on that `HEAD`. Push only when the verdict is
  `VERDICT: APPROVE`. Do not change `~/.ssh`, the `pr-review.remote` git setting or `PR_REVIEW_*` variables
  to get around a failure. Include the verdict in the summary.
- The `pr-review` skill has the review steps, the Copilot poll, and the fallback model commands.

# Pull requests

- Open new pull requests as drafts (`gh pr create --draft`). After every push, request a Copilot review.
- Never merge pull requests. The `pr-review` skill says when a draft becomes ready.

# Safety

- Never print, commit or paste secrets (tokens, `.env` files, keys, passwords).
- There are no cloud credentials in this environment; do not add any.
- Never post to chat tools, issue trackers or GitHub comments on the user's behalf unless the task says so.
