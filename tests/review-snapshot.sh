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
  sed -e 's|^n=<n> repo=<owner>/<repo>$|n=1 repo=owner/repo|' \
      -e 's|/tmp/pr-review-requested|"$SNAPSHOT_FIXTURE"/pr-review-requested|g' >"$work/snapshot.sh"
check "the script is found and has no placeholder left" 'grep -q "^n=1 repo=owner/repo$" "$work/snapshot.sh" && ! grep -q "=<" "$work/snapshot.sh"'

# A pull request that brings hooks and hides a change behind .gitattributes.
git init -q -b main "$work/origin"
cd "$work/origin"
echo one >deploy.sh
git add . && git commit -qm base
git clone -q "$work/origin" "$work/user"
git config uploadpack.allowFilter true
git clone -q --no-checkout --filter=blob:none "file://$work/origin" "$work/partial"
git checkout -q -b pr
mkdir .hooks
for hook in post-index-change post-checkout; do
  printf '#!/bin/sh\necho ran >>"%s/hook-ran"\n' "$work" >".hooks/$hook"
done
chmod +x .hooks/*
printf '%s\n' '*.sh binary' '*.bin filter=broken' '*.txt diff=driver' '*.md working-tree-encoding=UTF-16LE' \
  '*.id ident' '*.crlf text eol=crlf' >.gitattributes
printf '$Id:%s$\n' 'release override' >literal.id
echo line >line.crlf
echo encoded | iconv -f UTF-8 -t UTF-16LE >doc.md
echo pointer >data.bin
printf '[submodule "module"]\n\tpath = module\n\turl = ./module\n\tignore = all\n' >.gitmodules
printf '%s\n' text 'cc -O2' >note.txt
echo odd >./--output=x
printf '#!/bin/sh\necho ran >>"%s/driver-ran"\ncat "$@"\n' "$work" >driver.sh
chmod +x driver.sh
git update-index --add --cacheinfo "160000,$(git rev-parse main),module"
echo hidden >>deploy.sh
git add doc.md line.crlf ./--output=x .gitattributes .gitmodules .hooks deploy.sh data.bin note.txt driver.sh &&
  git update-index --add --cacheinfo "100644,$(git hash-object -w --no-filters literal.id),literal.id" && git commit -qm change
head=$(git rev-parse HEAD)
git update-ref refs/pull/1/head "$head"
git branch other "$(git commit-tree -m other "main^{tree}")"
git checkout -q -f main

# The user runs hooks from a path inside each checkout and has a filter that fails, like Git LFS without the object.
git commit -q --allow-empty -m "main moved on since the clone"
cd "$work/user"
git config core.hooksPath .hooks
git config --global core.hooksPath .hooks
git config --global filter.broken.smudge false
git config --global filter.broken.clean cat
git config --global filter.broken.required true
git config --global diff.driver.textconv ./driver.sh
git config --global diff.ignoreSubmodules all
git config --global remote.origin.partialclonefilter blob:none
export XDG_CONFIG_HOME=$work/xdg
mkdir -p "$work/xdg/git"
echo '*.txt binary' >"$work/xdg/git/attributes"
# Only this clone knows how to reach the origin, like a login set for one repository.
git remote set-url origin example:origin
git config remote.origin.promisor false
git config "url.$work/origin.insteadOf" example:origin
# A newer Git would store refs from this bundle in the clone.
git -C "$work/origin" bundle create -q "$work/pr.bundle" pr
git config fetch.bundleURI "file://$work/pr.bundle"
# shellcheck disable=SC2034
refs=$(git for-each-ref)
mkdir "$work/bin"
real=$(command -v git)
cat >"$work/bin/gh" <<GH
#!/bin/sh
echo call >>"$work/gh-calls"
[ ! -e "$work/api-fails" ] || [ "\$(wc -l <"$work/gh-calls")" -lt 2 ] || exit 1
echo main
GH
# Moves a ref right after the first command named in move-after.
cat >"$work/bin/git" <<GIT
#!/bin/sh
case " \$* " in *" fetch "*) [ ! -e "$work/fetch-fails" ] || { echo "disk full" >&2; exit 128; } ;; esac
"$real" "\$@" || exit
case " \$* " in *" \$(cat "$work/move-after" 2>/dev/null || echo none) "*)
  unset GIT_OBJECT_DIRECTORY
  if [ -s "$work/move" ]; then "$real" -C "$work/origin" update-ref "\$(cat "$work/move")" "\$("$real" -C "$work/origin" rev-parse other)"; fi ;;
esac
GIT
chmod +x "$work/bin/gh" "$work/bin/git"
snapshot() { rm -f "$work/gh-calls"; SNAPSHOT_FIXTURE=$work PATH=$work/bin:$PATH bash "$work/snapshot.sh" >"$work/out" 2>&1; }
run_dir() { sed -n 's/^run: //p' "$work/out"; }

check "takes a snapshot" 'snapshot'
run=$(run_dir)
check "prints the head" 'grep -qx "head: $head" "$work/out"'
check "the checkout is the head of the pull request" '[ "$(git -C "$run/checkout" rev-parse HEAD)" = "$head" ]'
check "a .gitattributes of the pull request hides nothing" 'grep -qx "+hidden" "$run/pr.diff"'
check "attributes of the user hide nothing" 'grep -qx "+text" "$run/pr.diff"'
check "a submodule change is in the diff and the file list" 'grep -q "^+Subproject commit" "$run/pr.diff" && grep -q "module$" "$run/files.txt"'
"$run/git" status --short >/dev/null
"$run/git" diff "$head^" "$head" >"$work/later-diff"
"$run/git" diff-tree -p "$head" >"$work/later-tree"
"$run/git" grep -n hidden "$head" >"$work/later-grep" || true
"$run/git" show "$head" >"$work/later-show"
shows_all() { grep -qx "+hidden" "$1" && grep -q "^+Subproject commit" "$1"; }
check "files of the pull request hide nothing after the checkout" 'shows_all "$work/later-diff" && shows_all "$work/later-show" && shows_all "$work/later-tree" &&
  grep -q "deploy.sh:2:hidden" "$work/later-grep"'
GIT_EXTERNAL_DIFF=./driver.sh GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=diff.driver.textconv GIT_CONFIG_VALUE_0=./driver.sh \
  "$run/git" diff "$head^" >"$work/diff" 2>&1 || true
GIT_PAGER=./driver.sh python3 -c 'import pty, sys; pty.spawn(sys.argv[1:])' "$run/git" show "$head" >"$work/show" </dev/null || true
refuses() { ! "$run/git" "$@" >/dev/null 2>"$work/refused" && grep -q "^not available here" "$work/refused"; }
cp "$run/pr.diff" "$work/saved.diff"
check "the wrapper refuses options that write or start a program" 'refuses diff "--output=$run/pr.diff" "$head^" && refuses show --outp "$run/pr.diff" &&
  refuses grep -O./driver.sh text && refuses grep -nO./driver.sh text && refuses grep --open-files=./driver.sh text &&
  refuses grep -e -- -O./driver.sh && refuses grep -ne -- -O./driver.sh && refuses grep -f -e -O./driver.sh &&
  refuses diff -S -- "--output=$run/pr.diff" &&
  cmp -s "$run/pr.diff" "$work/saved.diff" && [ ! -e "$work/driver-ran" ]'
check "the wrapper takes any pattern after -e and odd paths after ./" '"$run/git" grep -e -O2 -- note.txt | grep -qx "note.txt:cc -O2" &&
  "$run/git" diff "$head^" "$head" -- ./--output=x | grep -qx "+odd" && [ "$("$run/git" show "$head:--output=x")" = odd ]'
check "the wrapper refuses to change the checkout" 'refuses reset --hard "$head^" && refuses clone . "$work/copy" && [ "$("$run/git" rev-parse HEAD)" = "$head" ]'
same_as_commit() {
  "$run/git" ls-tree -r "$head" | while read -r _ type blob path; do
    [ "$type" != blob ] || "$run/git" cat-file blob "$blob" | cmp - "$run/checkout/$path" || return 1
  done
}
check "every file in the checkout is as in the commit" 'same_as_commit && grep -q "release override" "$run/checkout/literal.id"'
check "an encoding from the pull request hides nothing in the checkout" 'grep -qx encoded "$run/checkout/doc.md" && "$run/git" grep -q encoded -- doc.md'
check "the wrapper refuses other commands" '! "$run/git" format-patch -1 2>/dev/null && ! "$run/git" -p show 2>/dev/null && [ -z "$("$run/git" status --short)" ]'
check "no diff driver or pager of the user runs a file of the pull request" '[ -x "$run/checkout/driver.sh" ] && [ ! -e "$work/driver-ran" ] &&
  grep -q "^+text" "$work/diff" && grep -q "+text" "$work/show"'
check "no hook of the pull request runs, also for later commands" '[ -x "$run/checkout/.hooks/post-checkout" ] && [ ! -e "$work/hook-ran" ]'
check "a filter of the user does not stop the checkout" 'grep -qx pointer "$run/checkout/data.bin"'
# The global filter would make cat-file fetch the missing commit.
check "the user's clone is left as it was" '[ -z "$(git status --short)" ] && [ "$(git worktree list | wc -l)" -eq 1 ] && [ "$(git branch --show-current)" = main ] && [ "$(git for-each-ref)" = "$refs" ] && [ ! -e .git/FETCH_HEAD ] && ! GIT_CONFIG_GLOBAL=/dev/null git cat-file -e "$head" 2>/dev/null'
rm -rf -- "$run"

stops() { ! snapshot && grep -q "changed meanwhile" "$work/out" && ! grep -q "^head:" "$work/out"; }
for when in ls-remote fetch; do for ref in refs/pull/1/head refs/heads/main; do
  echo "$when" >"$work/move-after"
  old=$(git -C "$work/origin" rev-parse "$ref")
  echo "$ref" >"$work/move"
  check "stops when $ref moves after $when" 'stops'
  rm -rf -- "$(run_dir)" "$work/move"
  git -C "$work/origin" update-ref "$ref" "$old"
done; done
echo ls-remote >"$work/move-after"
touch "$work/api-fails"
check "a failed last look is an error, not a move" '! snapshot && ! grep -q -e "changed meanwhile" -e "^head:" "$work/out" &&
  [ "$(wc -l <"$work/gh-calls")" -eq 2 ] && [ "$(git -C "$(run_dir)/checkout" rev-parse HEAD)" = "$head" ]'
rm -rf -- "$(run_dir)" "$work/api-fails"
run=

refused() { ! snapshot && grep -q "this clone cannot be used" "$work/out" && ! grep -q "^head:" "$work/out"; }
git clone -q --depth=1 "file://$work/origin" "$work/shallow"
cd "$work/shallow"
check "a shallow clone is refused with its reason" 'refused'
cd "$work/partial"
# Under a global filter, Git does not record in the clone that it is partial.
git config --unset remote.origin.promisor
git config --unset remote.origin.partialclonefilter
check "a clone without all files is refused, also when its settings do not say so" 'refused'
rm -rf -- "$(run_dir)"
git clone -q --no-checkout --template= -c core.hooksPath=/dev/null "file://$work/origin" "$work/full"
cd "$work/full"
touch "$work/fetch-fails"
check "a failed fetch while origin answers refuses the clone and shows the error" 'refused && grep -q "disk full" "$work/out"'
rm -rf -- "$(run_dir)"
echo refs/pull/1/head >"$work/move"
check "a failed fetch after the pull request moved is a move" 'stops'
rm -rf -- "$(run_dir)" "$work/fetch-fails" "$work/move"
git -C "$work/origin" update-ref refs/pull/1/head "$head"
check "a new full clone is accepted under a global filter" 'snapshot'
run=$(run_dir)

if [ "$fails" != 0 ]; then
  echo "$fails case(s) failed"
  exit 1
fi
echo "all cases passed"
