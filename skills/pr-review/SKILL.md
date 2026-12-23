---
name: pr-review
description: >-
  Use when pushing a branch, opening or updating a pull request, requesting a
  Copilot review, or acting on a VERDICT from pr-review. Covers the review
  server, blocking items, the Copilot poll, and the fallback model review.
---

# Review before pushing

The always-loaded rules already require a committed `HEAD`, `pr-review`, and `VERDICT: APPROVE` before a push. This skill is the procedure. The container also runs `pr-review` on `git push` of the current branch.

- Before review, check that each agent's commits have been recorded with `pr-review record-author <family> <sha>` as described in the shared rules. The command can be repeated safely. Record only known authors.
- Run `pr-review` in the repository after the work is committed. It reviews that `HEAD` against the pull request's base branch, or the default branch. `pr-review <base>` names the base. Uncommitted changes are not reviewed.
- The branch is sent over SSH to the review server. A run takes a few minutes. Wait for it. It prints progress, then the report, and ends with `VERDICT: APPROVE` or `VERDICT: REQUEST_CHANGES`. The exit code is 0 only on `APPROVE`.
- On `REQUEST_CHANGES`, fix every item under "Blokujące", commit, and run `pr-review` again. The next review is incremental and rechecks those items. "Sugestie" are optional; mention the ones you left in the summary. A new commit needs a new review before it is pushed.
- If a blocking item is wrong, do not push around it. Explain why in the summary and ask the user.
- The server may also run the repository's lint and tests. The report says whether it did. A failure there blocks. Run the checks yourself first anyway.
- If `pr-review` fails because of a connection, a refusal, or a missing verdict, report its last lines and do not push.

# Pull requests

- Open new pull requests as drafts (`gh pr create --draft`).
- After every push to an open pull request, request a review from Copilot in the same step (`gh pr edit <PR> --add-reviewer @copilot`). Confirm that `copilot-pull-request-reviewer` is listed, and say in the summary that you did.
- Poll for Copilot's review of the current head every 5 minutes (`gh pr view <PR> --json reviews`, `gh api repos/{owner}/{repo}/pulls/<PR>/comments`). Stop after 60 minutes without a review and say so. Address the comments, push, and request the review again.
- If Copilot does not review the current head within those 60 minutes, or cannot review it, choose two independent reviewers from the list below. Each reviews the pull request on its own.
  - Claude: always Claude Opus 5.5 (`claude -p --model claude-opus-5-5`), never another Claude model;
  - OpenAI: the highest model available to Codex (`codex review -c model="<model>" --base <base branch>`);
  - Grok: the highest model available to the Grok CLI (`grok -p --model <model>`).
  For each commit since the last review, check the family names under `$(git rev-parse --path-format=absolute --git-common-dir)/pr-review/authors/<sha>/`, the conversation and any older `Co-Authored-By` trailers.
  Exclude each contributing model family from Claude, OpenAI (Codex) and Grok, including models used through another client. For example, OpenAI and Grok review a change by Copilot using Claude. If only one independent family remains, it reviews alone. If none remain, report that independent review is unavailable.
- The agent that changed the code then reads the reviews: it fixes every finding it agrees with, explains in the summary why it rejects any other, and names the reviewers and their models. Push the fixes and repeat the reviews for the new head.
- Mark a pull request ready for review (`gh pr ready <PR>`) only once Copilot's review of the current head, or the local reviews that replaced it, have no open issues. Never merge pull requests.
