#!/usr/bin/env bash
# Tests for the snapshot script in skills/pr-review-requested/SKILL.md, with a local origin and a stub gh.
# Usage: tests/review-snapshot.sh
# shellcheck disable=SC2016
set -euo pipefail
here=$(cd "$(dirname "$0")/.." && pwd)
work=$(mktemp -d)
run=
trap 'rm -rf -- "$work" ${run:+"$run"}' EXIT
fails=0
check() { if eval "$2"; then echo "ok   $1"; else echo "FAIL $1"; fails=$((fails + 1)); fi; }
# Only the configuration made here, not that of whoever runs the tests.
export GIT_CONFIG_GLOBAL=$work/gitconfig GIT_CONFIG_NOSYSTEM=1
git config --global user.name test
git config --global user.email test@example.com

# The fenced block that starts with "set -eu", with the placeholders filled in.
awk '/^```bash$/ { block = ""; on = 1; next } /^```$/ { if (on && block ~ /^set -eu\n/) { printf "%s", block; exit } on = 0 }
     on { block = block $0 "\n" }' "$here/skills/pr-review-requested/SKILL.md" |
  sed 's|^n=<n> repo=<owner>/<repo>$|n=1 repo=owner/repo|' >"$work/snapshot.sh"
check "the script is found and has no placeholder left" 'grep -q "^n=1 repo=owner/repo$" "$work/snapshot.sh" && ! grep -q "=<" "$work/snapshot.sh"'

# A pull request that brings hooks and hides a change behind .gitattributes.
git init -q -b main "$work/origin"
cd "$work/origin"
echo one >deploy.sh
git add . && git commit -qm base
git checkout -q -b pr
mkdir .hooks
for hook in post-index-change post-checkout; do
  printf '#!/bin/sh\necho ran >>"%s/hook-ran"\n' "$work" >".hooks/$hook"
done
chmod +x .hooks/*
printf '%s\n' '*.sh binary' '*.bin filter=broken' >.gitattributes
echo pointer >data.bin
echo hidden >>deploy.sh
git add . && git commit -qm change
head=$(git rev-parse HEAD)
git update-ref refs/pull/1/head "$head"
git checkout -q main

# The user runs hooks from a path inside each checkout and has a filter that fails, like Git LFS without the object.
git clone -q "$work/origin" "$work/user"
cd "$work/user"
git config core.hooksPath .hooks
git config --global core.hooksPath .hooks
git config --global filter.broken.smudge false
git config --global filter.broken.clean cat
git config --global filter.broken.required true
mkdir "$work/bin"
cat >"$work/bin/gh" <<'GH'
#!/bin/sh
echo "$(cat "$STUB/head") main"
[ ! -e "$STUB/moves" ] || echo 0000000000000000000000000000000000000000 >"$STUB/head"
GH
cat >"$work/bin/git" <<GIT
#!/bin/sh
if [ "\$1" = ls-remote ] && [ -e "$work/base-moves" ]; then "$(command -v git)" -C "$work/origin" update-ref refs/heads/main "$head"; fi
exec "$(command -v git)" "\$@"
GIT
chmod +x "$work/bin/gh" "$work/bin/git"
echo "$head" >"$work/head"
snapshot() { STUB=$work PATH=$work/bin:$PATH bash "$work/snapshot.sh" >"$work/out" 2>&1; }
run_dir() { sed -n 's/^run: //p' "$work/out"; }

check "takes a snapshot" 'snapshot'
run=$(run_dir)
check "prints the head" 'grep -qx "head: $head" "$work/out"'
check "the checkout is the head of the pull request" '[ "$(git -C "$run/checkout" rev-parse HEAD)" = "$head" ]'
check "a .gitattributes of the pull request hides nothing" 'grep -qx "+hidden" "$run/pr.diff"'
git -C "$run/checkout" status --short >/dev/null
git -C "$run/checkout" diff >/dev/null
check "no hook of the pull request runs, also for later commands" '[ -x "$run/checkout/.hooks/post-checkout" ] && [ ! -e "$work/hook-ran" ]'
check "a filter of the user does not stop the checkout" 'grep -qx pointer "$run/checkout/data.bin"'
check "the user's clone is left as it was" '[ -z "$(git status --short)" ] && [ "$(git worktree list | wc -l)" -eq 1 ] && [ "$(git branch --show-current)" = main ]'
rm -rf -- "$run"

stops() { ! snapshot && grep -q "changed meanwhile" "$work/out" && ! grep -q "^head:" "$work/out"; }
echo 1111111111111111111111111111111111111111 >"$work/head"
check "stops when the fetched head is not the one GitHub named" 'stops'
rm -rf -- "$(run_dir)"
echo "$head" >"$work/head"
touch "$work/moves"
check "stops when the pull request changes meanwhile" 'stops'
rm -rf -- "$(run_dir)"
rm "$work/moves"
echo "$head" >"$work/head"
touch "$work/base-moves"
check "stops when only the target branch moves" 'stops'
run=$(run_dir)

if [ "$fails" != 0 ]; then
  echo "$fails case(s) failed"
  exit 1
fi
echo "all cases passed"
