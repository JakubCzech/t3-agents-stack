# Code review in T3

For the agent's own branch, ask the working thread to review the committed changes or invoke
`$t3-review`. The [shared rules](../rules/AGENTS.md) require this before every push.
The [skill](../skills/t3-review/SKILL.md) contains the instructions for both threads.

## What happens

1. The author commits the intended changes, records the contributing agent families and runs the
   project's checks. The author fetches the PR target or the repository's default branch.
2. The author runs `/usr/local/lib/agents/review-context prepare <remote>/<branch>`. The helper identifies the
   commit, target tip, merge base and contributing families. It scans added lines in the commit
   range, including changes later reverted. A suspected secret is reported by commit ID.
3. The author delegates to a new T3 review thread, preferably on another model family. The
   reviewer reads the committed changes, checks affected callers and replies with findings and
   a verdict. The reviewer does not run code or publish feedback.
4. The author verifies the findings. A blocker requires a fix and a fresh review. Before
   pushing, the author verifies that the approved snapshot still matches the branch and target.
   Without a completed review or passing checks, the agent stops before the push.

The parent needs access to T3 delegation and a working provider. With one provider, a new thread
can supply a fresh review on the same family. The author discloses this. A standalone CLI session
without T3 delegation can prepare changes, but the agent must finish the review in T3 before pushing.

## Local commands

For a branch targeting `origin/main`, after an agent using Codex commits a change, the sequence is

```sh
/usr/local/lib/agents/review-context record-author codex
git fetch --no-tags origin refs/heads/main:refs/remotes/origin/main
/usr/local/lib/agents/review-context prepare origin/main
```

The helper uses Git and Python's standard library. Run it from the checkout. It writes no approval,
installs no hook, runs no project checks and calls no review provider. The scan recognizes common
token shapes and private key headers. It cannot detect every secret. Merge commits are compared
with their first parent, so a line inherited from another branch can also trigger a warning. See
[commit authorship](instances.md#commit-authorship) for marker storage and migration.

## After opening a pull request

The T3 thread that opens a PR follows it through required CI and two automated reviews. It
starts with a draft and checks the reviewed commit and draft CI before marking it ready.
If the user requests a draft only, the thread leaves it in draft and reports any reviews that
require a ready PR.

The thread reads the `Codex Review Summary` comment in the PR conversation, including edits,
and the latest `Cursor Bugbot` check from the Cursor app. Both must cover the latest commit.
A push invalidates the previous results.
T3 watches the PR for updates even after required CI passes. A missing provider or an unavailable
watch leaves the review incomplete. The stack does not install GitHub apps or change repository
settings. GitHub may still trigger Copilot independently. The agent neither requests nor waits
for it. The [skill](../skills/t3-review/SKILL.md#follow-your-pull-request) describes the checks
and how to handle findings. T3 reacts to PR events. An optional check that appears only after
required CI finishes may need a manual recheck if no event wakes the thread.

## Trust and review history

This is an agent instruction. A person using Git directly can push without any T3 verdict, subject
to the project's own hooks and server permissions. Keep repository CI and branch protection in
place for checks that must apply to all clients.

Find the review discussion in T3. There is no separate dashboard, approval cache, audit export,
SSH review server or automatic reply to `/pr-review` comments. The reviewer shares the workspace
and uses the configured model provider. A separate conversation gives it independent context but
does not isolate credentials or files. Only run project checks on code you trust.

## Incoming reviews

Use [pr-review-requested](../skills/pr-review-requested/SKILL.md) for a PR assigned to the user.
It reads a separate snapshot, uses CI results and drafts feedback without running the PR or
posting to GitHub. Its optional [webhook task](instances.md#agent-rules) handles review requests,
not comment commands. It does not approve the agent's own branch.
