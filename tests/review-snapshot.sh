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
git_() { /usr/bin/env git -c user.name=test -c user.email=test@example.com "$@"; }

# The fenced block that starts with "set -eu", with the placeholders filled in.
awk '/^```bash$/ { block = ""; on = 1; next } /^```$/ { if (on && block ~ /^set -eu\n/) { printf "%s", block; exit } on = 0 }
     on { block = block $0 "\n" }' "$here/skills/pr-review-requested/SKILL.md" |
  sed 's|^n=<n> repo=<owner>/<repo>$|n=1 repo=owner/repo|' >"$work/snapshot.sh"
check "the script is found and has no placeholder left" 'grep -q "^n=1 repo=owner/repo$" "$work/snapshot.sh" && ! grep -q "=<" "$work/snapshot.sh"'

# A pull request that brings hooks and hides a change behind .gitattributes.
git init -q -b main "$work/origin"
cd "$work/origin"
echo one >deploy.sh
git_ add . && git_ commit -qm base
git checkout -q -b pr
mkdir .hooks
for hook in post-index-change post-checkout; do
  printf '#!/bin/sh\necho ran >>"%s/hook-ran"\n' "$work" >".hooks/$hook"
done
chmod +x .hooks/*
echo '*.sh binary' >.gitattributes
echo hidden >>deploy.sh
git_ add . && git_ commit -qm change
head=$(git rev-parse HEAD)
git update-ref refs/pull/1/head "$head"
git checkout -q main

# The user's clone runs hooks from a path inside the checkout.
git clone -q "$work/origin" "$work/user"
cd "$work/user"
git config core.hooksPath .hooks
mkdir "$work/bin"
cat >"$work/bin/gh" <<'GH'
#!/bin/sh
echo "$(cat "$STUB/head") main"
[ ! -e "$STUB/moves" ] || echo 0000000000000000000000000000000000000000 >"$STUB/head"
GH
chmod +x "$work/bin/gh"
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
check "the user's clone is left as it was" '[ -z "$(git status --short)" ] && [ "$(git worktree list | wc -l)" -eq 1 ] && [ "$(git branch --show-current)" = main ]'
rm -rf -- "$run"

touch "$work/moves"
check "stops when the pull request changes meanwhile" '! snapshot && grep -q "changed meanwhile" "$work/out" && ! grep -q "^head:" "$work/out"'
run=$(run_dir)

if [ "$fails" != 0 ]; then
  echo "$fails case(s) failed"
  exit 1
fi
echo "all cases passed"
