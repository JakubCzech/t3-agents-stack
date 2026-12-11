#!/usr/bin/env bash
# Tests for bin/start-agents in a temporary home: no container needed. Usage: tests/start-agents.sh
# shellcheck disable=SC2016
set -euo pipefail
here=$(cd "$(dirname "$0")/.." && pwd)
script=$here/bin/start-agents
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
fails=0
ok() { echo "ok   $1"; }
fail() { echo "FAIL $1"; fails=$((fails + 1)); }
check() { if eval "$2"; then ok "$1"; else fail "$1"; fi; }

mkdir -p "$work/rules" "$work/home"
echo "rules v1" >"$work/rules/AGENTS.md"
run() { HOME=$work/home AGENTS_RULES=$work/rules/AGENTS.md "$script" "$@" >"$work/out" 2>&1; }
home=$work/home

check "runs the given command (exec, its exit code)" 'run sh -c "echo started; exit 7"; [ $? = 7 ] && grep -qx started "$work/out"'
run true
check "links ~/.claude/CLAUDE.md to the rules" '[ "$(readlink "$home/.claude/CLAUDE.md")" = "$work/rules/AGENTS.md" ]'
check "links ~/.codex/AGENTS.md to the rules" '[ "$(readlink "$home/.codex/AGENTS.md")" = "$work/rules/AGENTS.md" ]'
check "links ~/.gemini/GEMINI.md to the rules" '[ "$(readlink "$home/.gemini/GEMINI.md")" = "$work/rules/AGENTS.md" ]'
check "links ~/.agents/skills/synced to the Claude skills" '[ "$(readlink "$home/.agents/skills/synced")" = ../../.claude/skills/synced ]'
mkdir -p "$home/.claude/skills/synced/b/docx"
check "the skills link resolves once Claude has synced" '[ -d "$home/.agents/skills/synced/b/docx" ]'
echo "rules v2" >"$work/rules/AGENTS.md.new" && mv "$work/rules/AGENTS.md.new" "$work/rules/AGENTS.md"
check "a replaced rules file is seen through the link" 'grep -qx "rules v2" "$home/.claude/CLAUDE.md" && grep -qx "rules v2" "$home/.codex/AGENTS.md" && grep -qx "rules v2" "$home/.gemini/GEMINI.md"'
check "a second run changes nothing and keeps no copies" 'run true && [ -z "$(ls -A "$home/.claude" | grep local-)" ] && [ ! -s "$work/out" ]'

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
check "missing rules: a warning, and the command still runs" \
  'HOME=$home AGENTS_RULES=$work/none "$script" sh -c "echo started" >"$work/out" 2>&1 && grep -q "missing" "$work/out" && grep -qx started "$work/out"'
# A file where the directory should be: the link cannot be made (also as root, unlike a chmod).
mv "$home/.codex" "$work/codex" && : >"$home/.codex" && rm -f "$work/ran"
check "a link that cannot be made does not stop the command" \
  'run touch "$work/ran"; [ -e "$work/ran" ] && grep -q "cannot create $home/.codex" "$work/out" && [ -L "$home/.claude/CLAUDE.md" ]'
rm "$home/.codex" && mv "$work/codex" "$home/.codex"
check "no command: exit 2" '! run && grep -q "no command" "$work/out"'

if [ "$fails" != 0 ]; then
    echo "$fails case(s) failed"
    exit 1
fi
echo "all cases passed"
