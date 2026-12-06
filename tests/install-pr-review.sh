#!/usr/bin/env bash
# Tests for reviewer/bin/install-pr-review with a local repository and stub gh/pr-review: no network,
# no logins. Usage: tests/install-pr-review.sh   (exit 0 when every case passes)
# Case conditions are eval'd strings, so their expansions happen at check time on purpose.
# shellcheck disable=SC2016,SC2034
set -euo pipefail
here=$(cd "$(dirname "$0")/.." && pwd)
script=$here/reviewer/bin/install-pr-review
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
fails=0

ok() { echo "ok   $1"; }
fail() { echo "FAIL $1"; fails=$((fails + 1)); }
check() { if "${@:2}"; then ok "$1"; else fail "$1"; fi; }
commit() { git -C "$work/up" -c user.name=t -c user.email=t@t commit -q "$@"; }
# wait_for FILE: up to 20 s, so a slow host cannot make a case pass or fail by timing
wait_for() { local i; for i in $(seq 200); do [ -e "$1" ] && return 0; sleep 0.1; done; return 1; }

# Upstream branches, each with an install.sh that records the installed commit in $HOME/installed:
#   main (tag v1), dev; broken: records itself, then fails; slow: records itself, then waits to be killed.
git init -q -b main "$work/up"
recorder='git -C "$(dirname "$0")" rev-parse --short HEAD >"$HOME/installed"'
printf '#!/bin/sh\n%s\n' "$recorder" >"$work/up/install.sh"
chmod +x "$work/up/install.sh"
git -C "$work/up" add install.sh && commit -m one && git -C "$work/up" tag v1
git -C "$work/up" checkout -q -b dev && commit --allow-empty -m two
git -C "$work/up" checkout -q -b broken
printf '#!/bin/sh\n%s\nexit 1\n' "$recorder" >"$work/up/install.sh" && commit -am broken
git -C "$work/up" checkout -q -b slow dev
printf '#!/bin/sh\n%s\ntouch "$HOME/in-install"\nsleep 60\n' "$recorder" >"$work/up/install.sh" && commit -am slow
# slowprev: a previous version whose reinstall takes a while when $HOME/slow-reinstall exists
git -C "$work/up" checkout -q -b slowprev dev
printf '#!/bin/sh\nif [ -e "$HOME/slow-reinstall" ]; then touch "$HOME/in-rollback"; sleep 2; fi\n%s\n' "$recorder" \
  >"$work/up/install.sh" && commit -am slowprev
git -C "$work/up" checkout -q main
sha() { git -C "$work/up" rev-parse --short "$1"; }

# Stub gh: HOLD_CLONE=<dir> makes the clone signal "$dir/entered" and wait for "$dir/release".
mkdir -p "$work/bin" "$work/home"
cat >"$work/bin/gh" <<EOF
#!/bin/sh
case "\$1 \$2" in
  "auth status") exit 0 ;;
  "repo clone")
    dest=\$4; shift 5
    if [ -n "\${HOLD_CLONE:-}" ]; then
      touch "\$HOLD_CLONE/entered"
      i=0; while [ ! -e "\$HOLD_CLONE/release" ] && [ \$i -lt 200 ]; do sleep 0.1; i=\$((i+1)); done
    fi
    exec git clone "\$@" "file://$work/up" "\$dest" ;;
esac
exit 1
EOF
# Stub pr-review: FAIL_VERSION=1 makes `pr-review --version` fail.
printf '#!/bin/sh\n[ -z "${FAIL_VERSION:-}" ] || exit 3\necho "pr-review stub"\n' >"$work/bin/pr-review"
chmod +x "$work/bin/gh" "$work/bin/pr-review"

run() { HOME=$work/home PATH=$work/bin:$PATH PR_REVIEW_REPO=o/r "$script" "$@" >"$work/out" 2>&1; }
installed() { cat "$work/home/installed" 2>/dev/null; }
checkout() { git -C "$work/home/src/pr-review" rev-parse --short HEAD 2>/dev/null; }
leftovers() { find "$work/home/src" -maxdepth 1 -name 'pr-review.*' ! -name 'pr-review.old' | wc -l; }
is() { [ "$1" = "$2" ]; }
on_dev() { is "$(checkout)" "$(sha dev)" && is "$(installed)" "$(sha dev)"; }

check "default branch" eval 'run && is "$(installed)" "$(sha main)"'
check "branch" eval 'run dev && is "$(installed)" "$(sha dev)"'
check "tag" eval 'run v1 && is "$(installed)" "$(sha v1)"'

run dev
check "unknown name keeps the previous version" eval '! run nope && on_dev'
# broken records itself before failing, so getting dev back proves the previous version was reinstalled
check "a failed install.sh restores and reinstalls the previous version" eval '! run broken && on_dev'
check "a failed version check restores and reinstalls the previous version" \
  eval '! FAIL_VERSION=1 run main && on_dev'

mkdir -p "$work/home/src/pr-review.old" && echo keep >"$work/home/src/pr-review.old/mine"
check "pr-review.old is left alone" eval 'run main && [ -f "$work/home/src/pr-review.old/mine" ]'
run dev

# Interrupted during install.sh: the whole process group gets the signal, as with Ctrl-C in a terminal.
# TERM rather than INT: background jobs of a non-interactive shell start with SIGINT ignored, and an
# ignored signal cannot be trapped again. Both signals take the same rollback path in the installer.
start_bg() { HOME=$work/home PATH=$1:$work/bin:$PATH PR_REVIEW_REPO=o/r setsid "$script" "$2" >"$work/out" 2>&1 & pid=$!; }
stop_bg() { kill -KILL -- -"$pid" 2>/dev/null || true; wait "$pid" 2>/dev/null || true; }
# finished: wait up to 20 s for the background install; a stuck one is killed and counts as rc 124
finished() {
  local i
  for i in $(seq 200); do kill -0 "$pid" 2>/dev/null || break; sleep 0.1; done
  if kill -0 "$pid" 2>/dev/null; then kill -KILL -- -"$pid" 2>/dev/null || true; wait "$pid" 2>/dev/null || true; rc=124; return; fi
  wait "$pid" && rc=0 || rc=$?
}

rm -f "$work/home/in-install"
start_bg "$work/bin" slow
if wait_for "$work/home/in-install"; then
  kill -TERM -- -"$pid" 2>/dev/null || true; finished
  check "an interrupted install.sh restores and reinstalls the previous version (exit 143)" eval '[ "$rc" = 143 ] && on_dev'
else stop_bg; fail "an interrupted install.sh restores the previous version (install.sh never started)"; fi

# Interrupted right after the old checkout moved to the backup, before the new one is in place:
# a stub mv pauses there (only in this case).
mkdir -p "$work/pausebin"
cat >"$work/pausebin/mv" <<'EOF'
#!/bin/sh
/bin/mv "$@" || exit
case "$3" in *.prev.*/pr-review) touch "$HOME/after-backup"; sleep 60 ;; esac
EOF
chmod +x "$work/pausebin/mv"
rm -f "$work/home/after-backup"
start_bg "$work/pausebin" main
if wait_for "$work/home/after-backup"; then
  kill -TERM -- -"$pid" 2>/dev/null || true; finished
  check "an install interrupted between the two moves puts the previous checkout back" eval '[ "$rc" = 143 ] && on_dev'
else stop_bg; fail "an install interrupted between the two moves (the pause was never reached)"; fi

# A second signal while the previous version is being reinstalled must not stop the rollback.
run slowprev
touch "$work/home/slow-reinstall"; rm -f "$work/home/in-install" "$work/home/in-rollback"
start_bg "$work/bin" slow
if wait_for "$work/home/in-install"; then
  kill -TERM -- -"$pid" 2>/dev/null || true
  if wait_for "$work/home/in-rollback"; then
    kill -TERM -- -"$pid" 2>/dev/null || true; finished
    check "a second signal during the rollback does not stop the reinstall" \
      eval '[ "$rc" = 143 ] && is "$(checkout)" "$(sha slowprev)" && is "$(installed)" "$(sha slowprev)"'
  else stop_bg; fail "a second signal during the rollback (the rollback never started)"; fi
else stop_bg; fail "a second signal during the rollback (install.sh never started)"; fi
rm -f "$work/home/slow-reinstall"
run dev

# A first install that fails its version check leaves nothing behind.
first=$work/firsthome && mkdir -p "$first"
HOME=$first PATH=$work/bin:$PATH PR_REVIEW_REPO=o/r FAIL_VERSION=1 "$script" main >"$work/out" 2>&1 && rc=0 || rc=$?
check "a failed first install removes its unverified checkout" eval '[ "$rc" != 0 ] && [ ! -e "$first/src/pr-review" ]'

# A marker left by an earlier, killed run must not make a later failed clone delete $dir.
run dev
echo "pr-review.new.KILLED" >"$work/home/src/pr-review/.install-pr-review-new"
check "a stale marker does not let a failed clone remove the checkout" eval '! run nope && is "$(checkout)" "$(sha dev)"'
rm -f "$work/home/src/pr-review/.install-pr-review-new"

check "no temporary directories left" eval 'is "$(leftovers)" 0'

# Concurrency: the first install holds the lock inside its clone until the test releases it.
hold=$work/hold && mkdir -p "$hold"
HOLD_CLONE=$hold run v1 &
first=$!
if wait_for "$hold/entered"; then
  check "a second concurrent install is refused" \
    eval '! run main && grep -q "another install-pr-review is running" "$work/out"'
else
  fail "a second concurrent install is refused (the first install never reached its clone)"
fi
touch "$hold/release"
wait "$first" && rc=0 || rc=$?
check "the running install finishes with what it was asked for" \
  eval '[ "$rc" = 0 ] && is "$(checkout)" "$(sha v1)" && is "$(installed)" "$(sha v1)"'

if [ "$fails" != 0 ]; then echo "$fails case(s) failed"; exit 1; fi
echo "all cases passed"
