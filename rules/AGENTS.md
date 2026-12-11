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

# Git

- Never push to main/master or the default branch directly; always a feature branch and a pull request.
- Never force-push, rebase pushed commits, or delete remote branches without asking first.
- Never change git config. Before committing, check `git config user.name` and `git config user.email`;
  if either is empty, ask the user to set it instead of setting it yourself.
- Small, focused commits with imperative messages; reference the ticket if one exists.
- Keep the `Co-Authored-By` trailer your tool adds to commits.
- Before pushing, run the repository's lint and tests; if they fail, say so instead of pushing.
- Never skip git hooks: no `--no-verify` (or `-n` on commit), no `-c core.hooksPath=...`, no `SKIP=` for
  pre-commit. A hook that fails is a finding to fix or to report, not to bypass.
- Make checks pass by fixing the code, not by weakening the checks: do not loosen linter, formatter, type
  checker or pre-commit configuration, lower coverage thresholds, or add `# noqa`, `# type: ignore`,
  `eslint-disable`, `skip` or `xfail` to silence a failure. When such a change is right in itself (a false
  positive, a rule that does not fit the code), make it in its own commit and say why in the summary.

# Code review before pushing (pr-review)

- Before every push, commit your work and run `pr-review` in the repository. It reviews the committed `HEAD`
  against the base branch (the pull request's base, else the default branch; `pr-review <base>` names it).
  Uncommitted changes are not reviewed.
- It sends the branch over SSH to a separate review server, already set up for you. A run takes a few
  minutes: wait for it to finish, do not interrupt it. It prints progress, then the report, ending with
  `VERDICT: APPROVE` or `VERDICT: REQUEST_CHANGES`; the exit code is 0 only on `APPROVE`.
- Push only when the review of the current `HEAD` is `APPROVE`. On `REQUEST_CHANGES`, fix every item under
  "Blokujące", commit, and run `pr-review` again (the next review is incremental and rechecks those items).
  Suggestions ("Sugestie") are optional; mention the ones you left in your summary. A new commit needs a new
  review before it is pushed.
- If you believe a blocking item is wrong, do not push around it: explain why in your summary and ask the
  user.
- Depending on its settings the server also runs the repository's lint and tests (the report says whether it
  did; a failure there blocks). Either way, run them yourself first as described under Git.
- If `pr-review` fails (connection, refusal, no verdict), report its last lines and do not push. Do not change
  `~/.ssh`, the `pr-review.remote` git setting or `PR_REVIEW_*` variables to get around it.
- Include the verdict in your summary.

# Pull requests

- Open new pull requests as drafts (`gh pr create --draft`).
- After every push to an open pull request, request a review from Copilot in the same step
  (`gh pr edit <PR> --add-reviewer @copilot`), confirm that `copilot-pull-request-reviewer` is listed,
  and say in the summary that you did.
- Poll for Copilot's review of the current head every 5 minutes (`gh pr view <PR> --json reviews`,
  `gh api repos/{owner}/{repo}/pulls/<PR>/comments`); stop after 60 minutes without a review and say so.
  Address its comments right away, push, and request the review again.
- If Copilot does not review the current head within those 60 minutes, or cannot review it, have the pull
  request reviewed locally by the two model families other than the author's, each on its own:
  - Claude: always Claude Opus 5.5 (`claude -p --model claude-opus-5-5`), never another Claude model;
  - OpenAI: the highest model available to Codex (`codex review -c model="<model>" --base <base branch>`);
  - Grok: the highest model available to the Grok CLI (`grok -p --model <model>`).
  So changes made by Claude are reviewed by OpenAI and Grok, changes made by OpenAI/Codex by Claude and
  Grok, and changes made by Grok by Claude and OpenAI. Tell the author from the commits' `Co-Authored-By`
  trailers, or from the conversation. When the commits since the last review come from two families, the
  third reviews them alone.
- The agent that changed the code then analyses the reviews itself: it fixes every finding it agrees with,
  explains in the summary why it rejects any other, and names the reviewers and their models. Push the
  fixes and repeat the reviews for the new head.
- Mark a pull request ready for review (`gh pr ready <PR>`) only once Copilot's review of the current head,
  or the local reviews that replaced it, have no open issues. Never merge pull requests.

# Safety

- Never print, commit or paste secrets (tokens, `.env` files, keys, passwords).
- There are no cloud credentials in this environment; do not add any.
- Never post to chat tools, issue trackers or GitHub comments on the user's behalf unless the task says so.
