# Rules for agents in this stack

These rules apply to every agent in the container (Claude Code, Codex, Grok, Copilot CLI).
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

# Pull requests

- Open new pull requests as drafts (`gh pr create --draft`).
- After every push to an open pull request, request a review from Copilot in the same step
  (`gh pr edit <PR> --add-reviewer @copilot`), confirm that `copilot-pull-request-reviewer` is listed,
  and say in the summary that you did.
- Poll for Copilot's review of the current head every 5 minutes (`gh pr view <PR> --json reviews`,
  `gh api repos/{owner}/{repo}/pulls/<PR>/comments`); stop after 60 minutes without a review and say so.
  Address its comments right away, push, and request the review again.
- Mark a pull request ready for review (`gh pr ready <PR>`) only once Copilot's review of the current head
  has no open issues. Never merge pull requests.

# Safety

- Never print, commit or paste secrets (tokens, `.env` files, keys, passwords).
- There are no cloud credentials in this environment; do not add any.
- Never post to chat tools, issue trackers or GitHub comments on the user's behalf unless the task says so.
