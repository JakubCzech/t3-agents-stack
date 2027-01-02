#!/usr/bin/env bash
# Tests for bin/start-agents in a temporary home: no container needed. Usage: tests/start-agents.sh
# shellcheck disable=SC2016
set -euo pipefail
here=$(cd "$(dirname "$0")/.." && pwd)
script=$here/bin/start-agents
command -v jq >/dev/null || { echo "tests/start-agents.sh requires jq" >&2; exit 1; }
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
fails=0
ok() { echo "ok   $1"; }
fail() { echo "FAIL $1"; fails=$((fails + 1)); }
check() { if eval "$2"; then ok "$1"; else fail "$1"; fi; }

mkdir -p "$work/rules" "$work/home" "$work/skills/t3-review" "$work/skills/pr-review-requested"
echo "rules v1" >"$work/rules/AGENTS.md"
echo "skill v1" >"$work/skills/t3-review/SKILL.md"
echo "requested v1" >"$work/skills/pr-review-requested/SKILL.md"
export AGENTS_SKILLS=$work/skills
unset COPILOT_HOME
run() { HOME=$work/home AGENTS_RULES=$work/rules/AGENTS.md "$script" "$@" >"$work/out" 2>&1; }
home=$work/home
mkdir -p "$home/.claude/skills" "$home/.agents/skills/pr-review" "$home/.gemini/antigravity-cli/skills"
ln -s "$work/skills/pr-review" "$home/.claude/skills/pr-review"
ln -s "$work/personal" "$home/.gemini/antigravity-cli/skills/pr-review"

check "runs the given command (exec, its exit code)" 'run sh -c "echo started; exit 7"; [ $? = 7 ] && grep -qx started "$work/out"'
run true
check "links ~/.claude/CLAUDE.md to the rules" '[ "$(readlink "$home/.claude/CLAUDE.md")" = "$work/rules/AGENTS.md" ]'
check "links ~/.codex/AGENTS.md to the rules" '[ "$(readlink "$home/.codex/AGENTS.md")" = "$work/rules/AGENTS.md" ]'
check "links ~/.gemini/GEMINI.md to the rules" '[ "$(readlink "$home/.gemini/GEMINI.md")" = "$work/rules/AGENTS.md" ]'
check "links ~/.agents/skills/synced to the Claude skills" '[ "$(readlink "$home/.agents/skills/synced")" = ../../.claude/skills/synced ]'
check "links the review skill for Claude, Codex and Antigravity" \
  '[ "$(readlink "$home/.claude/skills/t3-review")" = "$work/skills/t3-review" ] &&
   [ "$(readlink "$home/.agents/skills/t3-review")" = "$work/skills/t3-review" ] &&
   [ "$(readlink "$home/.gemini/antigravity-cli/skills/t3-review")" = "$work/skills/t3-review" ]'
check "links the requested-review skill for Claude, Codex and Cursor" \
  '[ "$(readlink "$home/.claude/skills/pr-review-requested")" = "$work/skills/pr-review-requested" ] &&
   [ "$(readlink "$home/.agents/skills/pr-review-requested")" = "$work/skills/pr-review-requested" ]'
check "only the old stack-managed link is removed" \
  '[ ! -L "$home/.claude/skills/pr-review" ] && [ -d "$home/.agents/skills/pr-review" ] &&
   [ "$(readlink "$home/.gemini/antigravity-cli/skills/pr-review")" = "$work/personal" ]'
check "agent sessions have the review helper and standard Git" \
  'PATH=/usr/bin:/bin run sh -c "command -v review-context && command -v git" &&
   grep -Fxq "$here/bin/review-context" "$work/out" && grep -Fxq /usr/bin/git "$work/out"'
check "the shipped rules and skills start together in a fresh home" \
  'HOME=$work/fresh-stack AGENTS_RULES=$here/rules/AGENTS.md AGENTS_SKILLS=$here/skills "$script" true &&
   grep -Fq /etc/agents-skills/t3-review/SKILL.md "$work/fresh-stack/.codex/AGENTS.md" &&
   grep -qx "name: t3-review" "$work/fresh-stack/.agents/skills/t3-review/SKILL.md" &&
   test -r "$work/fresh-stack/.agents/skills/pr-review-requested/SKILL.md"'

check_pr_review_sources() {
  local file
  for file in "$work/fresh-stack/.codex/AGENTS.md" "$work/fresh-stack/.agents/skills/t3-review/SKILL.md"; do
    grep -Fq "Codex Review Summary" "$file" && grep -Fq "Cursor Bugbot" "$file" || return 1
  done
}
check "the installed PR rules and skill name both GitHub review sources" check_pr_review_sources

check_report_skill() {
  local dir
  for dir in .claude .agents .gemini/antigravity-cli; do
    test "$work/fresh-stack/$dir/skills/harmony-reports/SKILL.md" -ef "$here/skills/harmony-reports/SKILL.md" || return 1
  done
}
check "the Harmony reports skill is available in all three skill directories" check_report_skill
check "an existing personal reports skill is preserved" \
  'mkdir -p "$work/personal/.agents/skills/harmony-reports" &&
   echo mine >"$work/personal/.agents/skills/harmony-reports/SKILL.md" &&
   HOME=$work/personal AGENTS_RULES=$here/rules/AGENTS.md AGENTS_SKILLS=$here/skills "$script" true &&
   grep -qx mine "$work/personal/.agents/skills/harmony-reports/SKILL.md"'

# A local bare remote exercises the same command an agent gets, with no review service or verdict.
native_push() (
  export PATH=/usr/bin:/bin GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null
  run git init -q --bare "$work/remote" &&
    run git init -q -b feature "$work/source" &&
    run git -C "$work/source" -c user.name=test -c user.email=test@example.com commit -qm change --allow-empty &&
    run git -C "$work/source" remote add origin "$work/remote" &&
    run git -C "$work/source" push -q origin feature &&
    run git -C "$work/remote" show-ref --verify --quiet refs/heads/feature || return 1
  printf '#!/bin/sh\necho project-hook >&2\nexit 1\n' >"$work/source/.git/hooks/pre-push"
  chmod +x "$work/source/.git/hooks/pre-push"
  run git -C "$work/source" -c user.name=test -c user.email=test@example.com commit -qm next --allow-empty &&
    ! run git -C "$work/source" push -q origin feature && grep -qx project-hook "$work/out"
)
check "Git accepts a local push without a verdict and still honors the project hook" native_push
mkdir -p "$home/.claude/skills/synced/b/docx"
check "the skills link resolves once Claude has synced" '[ -d "$home/.agents/skills/synced/b/docx" ]'
echo "rules v2" >"$work/rules/AGENTS.md.new" && mv "$work/rules/AGENTS.md.new" "$work/rules/AGENTS.md"
check "a replaced rules file is seen through the link" 'grep -qx "rules v2" "$home/.claude/CLAUDE.md" && grep -qx "rules v2" "$home/.codex/AGENTS.md" && grep -qx "rules v2" "$home/.gemini/GEMINI.md"'
check "a second run changes nothing and keeps no copies" 'run true && [ -z "$(ls -A "$home/.claude" | grep local-)" ] && [ ! -s "$work/out" ]'

check_claude_settings() {
  jq -e '.attribution.commit == "" and .attribution.sessionUrl == false and
    (["Read(./.env)", "Read(./.env.*)", "Read(./secrets/**)"] - .permissions.deny == [])' \
    "$here/claude/managed-settings.json" >/dev/null
}
if check_claude_settings; then
  ok "Claude hides commit attribution and keeps the read restrictions"
else
  fail "Claude attribution or read restrictions"
fi
check "a new Copilot profile omits agent co-authors" \
  'jq -e ".includeCoAuthoredBy == false" "$home/.copilot/settings.json" >/dev/null &&
   [ -n "$(find "$home/.copilot/settings.json" -type f -perm 600 -print)" ]'
echo '{ "theme": "dark" } // personal settings' >"$work/existing"
cp "$work/existing" "$home/.copilot/settings.json"
check "startup preserves an existing Copilot profile byte for byte" \
  'run true && cmp "$work/existing" "$home/.copilot/settings.json"'
mkdir "$work/custom"
ln -s "$work/missing" "$work/custom/settings.json"
check "startup leaves a dangling settings link in a custom Copilot home alone" \
  'COPILOT_HOME=$work/custom run true && [ -L "$work/custom/settings.json" ] && [ ! -e "$work/missing" ]'
check "the default also applies in a fresh custom Copilot home" \
  'COPILOT_HOME=$work/fresh run true && jq -e ".includeCoAuthoredBy == false" "$work/fresh/settings.json" >/dev/null'
check "an unavailable Copilot home warns and still starts T3" \
  'COPILOT_HOME=$work/existing run touch "$work/ran-copilot" && [ -f "$work/ran-copilot" ] &&
   grep -q "could not set the Copilot commit default" "$work/out"'

rm "$home/.codex/AGENTS.md" && : >"$home/.codex/AGENTS.md"
check "an empty file (an old mount point) is replaced without a copy" \
  'run true && [ -L "$home/.codex/AGENTS.md" ] && [ -z "$(ls "$home/.codex" | grep local-)" ]'
rm "$home/.claude/CLAUDE.md" && echo "my own rules" >"$home/.claude/CLAUDE.md"
check "a file with content is kept as .local-<date> and replaced by the link" \
  'run true && [ -L "$home/.claude/CLAUDE.md" ] && grep -qx "my own rules" "$home"/.claude/CLAUDE.md.local-* && grep -q "kept the previous" "$work/out"'
rm "$home/.claude/CLAUDE.md" && echo "more rules" >"$home/.claude/CLAUDE.md"
check "a second kept file in the same second does not overwrite the first" \
  'run true && [ "$(cat "$home"/.claude/CLAUDE.md.local-* | sort | tr "\n" " ")" = "more rules my own rules " ]'
ln -sfn /elsewhere "$home/.codex/AGENTS.md"
check "a link to somewhere else is re-pointed" 'run true && [ "$(readlink "$home/.codex/AGENTS.md")" = "$work/rules/AGENTS.md" ]'
rm "$home/.agents/skills/synced" && mkdir -p "$home/.agents/skills/synced/mine"
check "a real skills directory is left alone, with a warning" \
  'run true && [ -d "$home/.agents/skills/synced/mine" ] && [ ! -L "$home/.agents/skills/synced" ] && grep -q "is a directory" "$work/out"'
rm "$home/.claude/skills/t3-review" && mkdir -p "$home/.claude/skills/t3-review/local"
check "a directory at the skill path stops startup" \
  '! run touch "$work/ran-skill-dir" && [ ! -e "$work/ran-skill-dir" ] && [ -d "$home/.claude/skills/t3-review/local" ]'
rm -rf "$home/.claude/skills/t3-review"
rm "$home/.agents/skills/pr-review-requested" && mkdir "$home/.agents/skills/pr-review-requested"
check "a directory at the requested-review path is left alone, with a warning, and T3 starts" \
  'run touch "$work/ran-requested-dir" && [ -e "$work/ran-requested-dir" ] &&
   [ ! -L "$home/.agents/skills/pr-review-requested" ] && grep -q "pr-review-requested is a directory" "$work/out"'
rmdir "$home/.agents/skills/pr-review-requested"
mv "$work/skills/pr-review-requested" "$work/requested"
check "a missing requested-review skill warns and T3 starts" \
  'run touch "$work/ran-requested-missing" && [ -e "$work/ran-requested-missing" ] &&
   grep -Fq "$work/skills/pr-review-requested/SKILL.md is missing" "$work/out"'
mv "$work/requested" "$work/skills/pr-review-requested"
check "a skills directory that is not mounted warns and still starts" \
  'HOME=$home AGENTS_RULES=$work/rules/AGENTS.md AGENTS_SKILLS=$work/none "$script" touch "$work/ran-nomount" >"$work/out" 2>&1 &&
   [ -e "$work/ran-nomount" ] && grep -q "not mounted" "$work/out"'
mkdir -p "$work/empty-skills"
check "a mounted skills directory without the skill stops startup" \
  '! HOME=$home AGENTS_RULES=$work/rules/AGENTS.md AGENTS_SKILLS=$work/empty-skills "$script" touch "$work/ran-empty" >"$work/out" 2>&1 &&
   [ ! -e "$work/ran-empty" ] && grep -Fq "$work/empty-skills/t3-review/SKILL.md" "$work/out"'
check "missing rules stop startup before running the command" \
  '! HOME=$home AGENTS_RULES=$work/none "$script" touch "$work/ran" >"$work/out" 2>&1 && [ ! -e "$work/ran" ] && grep -Fq "$work/none" "$work/out"'
# A file where the directory should be: the link cannot be made (also as root, unlike a chmod).
mv "$home/.codex" "$work/codex" && : >"$home/.codex"
check "a failed rule link stops startup before running the command" \
  '! run touch "$work/ran-codex" && [ ! -e "$work/ran-codex" ] && grep -Fq "$home/.codex" "$work/out"'
rm "$home/.codex" && mv "$work/codex" "$home/.codex"
rm "$home/.gemini/GEMINI.md" && mkdir -p "$home/.gemini/GEMINI.md/mine"
check "a directory at a required rule path is preserved and stops startup" \
  '! run touch "$work/ran-gemini" && [ ! -e "$work/ran-gemini" ] && [ -d "$home/.gemini/GEMINI.md/mine" ] && grep -Fq "$home/.gemini/GEMINI.md" "$work/out"'
rmdir "$home/.gemini/GEMINI.md/mine" "$home/.gemini/GEMINI.md"
check "startup recovers and relative rule paths resolve from the launch directory" \
  '(cd "$work" && HOME=$home AGENTS_RULES=rules/AGENTS.md "$script" true) >"$work/out" 2>&1 && [ "$home/.gemini/GEMINI.md" -ef "$work/rules/AGENTS.md" ]'
ln -s .codex/AGENTS.md "$home/custom-rules"
for source in "$home/.codex/AGENTS.md" "$home/custom-rules"; do
  check "rejects $source before changing any managed link" \
    '! HOME=$home AGENTS_RULES=$source "$script" touch "$work/ran-loop" >"$work/out" 2>&1 &&
     [ ! -e "$work/ran-loop" ] && grep -Fq "$home/.codex/AGENTS.md" "$work/out" &&
     [ "$(readlink "$home/.claude/CLAUDE.md")" = "$work/rules/AGENTS.md" ] &&
     [ "$(readlink "$home/.codex/AGENTS.md")" = "$work/rules/AGENTS.md" ] &&
     [ "$(readlink "$home/.gemini/GEMINI.md")" = "$work/rules/AGENTS.md" ]'
done
ln -s rules/AGENTS.md "$work/current-rules"
check "an external source symlink remains the live target" \
  'HOME=$home AGENTS_RULES=$work/current-rules "$script" true >"$work/out" 2>&1 &&
   [ "$(readlink "$home/.codex/AGENTS.md")" = "$work/current-rules" ] && [ "$home/.codex/AGENTS.md" -ef "$work/rules/AGENTS.md" ]'
rm "$home/.codex/AGENTS.md" && echo "keep me" >"$home/.codex/AGENTS.md"
check "using a managed file as the rules source leaves it intact and stops startup" \
  '! HOME=$home AGENTS_RULES=$home/.codex/AGENTS.md "$script" touch "$work/ran-self" >"$work/out" 2>&1 && [ ! -e "$work/ran-self" ] && grep -qx "keep me" "$home/.codex/AGENTS.md"'
chmod 000 "$work/rules/AGENTS.md"
# Root can still read mode 000. Exercise the check when the file is actually unreadable.
if [ ! -r "$work/rules/AGENTS.md" ]; then
  check "unreadable rules stop startup before running the command" \
    '! run touch "$work/ran-unreadable" && [ ! -e "$work/ran-unreadable" ] && grep -Fq "$work/rules/AGENTS.md" "$work/out"'
fi
chmod 600 "$work/rules/AGENTS.md"
check "no command: exit 2" '! run && grep -q "no command" "$work/out"'

if [ "$fails" != 0 ]; then
    echo "$fails case(s) failed"
    exit 1
fi
echo "all cases passed"
