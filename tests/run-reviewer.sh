#!/usr/bin/env bash
# run-reviewer refuses a host whose AppArmor does not keep mounts to bwrap, and warns when bwrap fails.
# It runs pr-review's watcher for GitHub comments only while the watcher's configuration enables it,
# and gives it the diff limit of such reviews.
set -euo pipefail
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
reviewer=
trap '[ -z "$reviewer" ] || kill "$reviewer" 2>/dev/null || true; rm -rf "$tmp"' EXIT

# The stubs answer only for the exact arguments; anything else exits 99, which counts as no refusal.
cat > "$tmp/unshare" <<'STUB'
#!/bin/sh
[ "$*" = "--user --map-root-user --mount true" ] || exit 99
exit "$UNSHARE"
STUB
cat > "$tmp/bwrap" <<'STUB'
#!/bin/sh
[ "$*" = "--ro-bind / / --dev-bind /dev /dev true" ] || exit 99
exit "$BWRAP"
STUB
cat > "$tmp/sysctl" <<'STUB'
#!/bin/sh
case "$*" in
  "-n kernel.apparmor_restrict_unprivileged_userns") echo "$USERNS" ;;
  "-n kernel.apparmor_restrict_unprivileged_unconfined") echo "$UNCONFINED" ;;
  *) exit 99 ;;
esac
STUB
# A minute between two looks at the watcher's configuration passes in 0.2 s.
cat > "$tmp/sleep" <<'STUB'
#!/bin/sh
[ "$1" != 60 ] || set -- 0.2
exec /bin/sleep "$@"
STUB
chmod +x "$tmp"/*
mkdir -p "$tmp/home/.local/bin" "$tmp/home/.config/pr-review"
export HOME=$tmp/home

# check <description> <exit code> <output pattern, empty = no output> <VAR=value>...  (exit 124 = still running)
check() {
  local what=$1 want=$2 pattern=$3 rc=0
  shift 3
  env -u CODEARTIFACT_DOMAIN -u REVIEWER_IP -u GITHUB_REVIEW_MAX_DIFF_BYTES \
    PATH="$tmp:$PATH" USERNS=1 UNCONFINED=1 UNSHARE=1 BWRAP=0 "$@" \
    timeout 2 reviewer/bin/run-reviewer > "$tmp/out" 2>&1 || rc=$?
  if [ "$rc" = "$want" ] && if [ -n "$pattern" ]; then grep -q "$pattern" "$tmp/out"; else [ ! -s "$tmp/out" ]; fi; then
    echo "ok   $what"
  else
    echo "FAIL $what (exit $rc): $(cat "$tmp/out")"
    exit 1
  fi
}

check "a restricted host starts without a warning" 124 ""
check "a host that does not restrict user namespaces is refused" 1 "userns is not 1" USERNS=0
check "a host without the setting is refused" 1 "userns is not 1" USERNS=
check "a host that lets a process change its profile is refused" 1 "unconfined is not 1" UNCONFINED=0
check "a process that may mount is refused" 1 "not refused a mount namespace" UNSHARE=0
check "a probe that cannot run is refused" 1 "not refused a mount namespace" UNSHARE=127
check "a failing bwrap is reported and the container stays up" 124 "bwrap does not work" BWRAP=1

# The watcher: records its diff limit and its start, and on SIGTERM records its end after a moment, as when it
# stops a review. With $HOME/fail it ends at once instead.
cat > "$HOME/.local/bin/pr-review" <<'STUB'
#!/bin/sh
trap '/bin/sleep 0.5; echo stopped >> "$HOME/stopped"; exit 0' TERM
echo "${PR_REVIEW_MAX_DIFF_BYTES-not set}" >> "$HOME/limit"
echo "$*" >> "$HOME/started"
[ ! -e "$HOME/fail" ] || exit 1
while :; do /bin/sleep 0.1; done
STUB
chmod +x "$HOME/.local/bin/pr-review"
config=$HOME/.config/pr-review/github.json

wait_for() { # <command...>: until it succeeds, for up to 20 s
  for _ in $(seq 200); do
    if "$@"; then return 0; fi
    /bin/sleep 0.1
  done
  echo "FAIL $what: no \"$*\" within 20 s: $(cat "$tmp/out")"
  exit 1
}
starts() { [ -e "$HOME/started" ] && [ "$(wc -l < "$HOME/started")" -ge "$1" ]; }
begin() { # <description> <VAR=value>...: a reviewer in the background, its pid in $reviewer
  what=$1
  shift
  rm -f "$HOME/started" "$HOME/stopped" "$HOME/limit"
  env -u CODEARTIFACT_DOMAIN -u REVIEWER_IP -u GITHUB_REVIEW_MAX_DIFF_BYTES \
    PATH="$tmp:$PATH" USERNS=1 UNCONFINED=1 UNSHARE=1 BWRAP=0 "$@" \
    reviewer/bin/run-reviewer > "$tmp/out" 2>&1 &
  reviewer=$!
}
end() { # stops the reviewer alone, as docker stop does
  kill "$reviewer"
  wait "$reviewer" || { echo "FAIL $what (exit $?): $(cat "$tmp/out")"; exit 1; }
  echo "ok   $what"
}
expect() { # <command...>
  "$@" || { echo "FAIL $what: not \"$*\": $(cat "$tmp/out")"; exit 1; }
}

begin "without a configuration the GitHub watcher is not started"
/bin/sleep 1
expect test ! -e "$HOME/started"
end

echo '{"enabled": false}' > "$config"
begin "a disabled GitHub watcher is not started, and starts once it is enabled"
/bin/sleep 1
expect test ! -e "$HOME/started"
expect test ! -s "$tmp/out"
echo '{"enabled": true}' > "$config"
wait_for starts 1
expect grep -qx "github watch" "$HOME/started"
end
what="stopping the reviewer waits for the GitHub watcher to stop"
expect test -e "$HOME/stopped"
echo "ok   $what"

touch "$HOME/fail"
begin "a GitHub watcher that ends is reported and started again"
wait_for starts 2
expect grep -q "GitHub watcher stopped (exit 1)" "$tmp/out"
end
rm "$HOME/fail"

limit_is() { # <description> <the limit the watcher gets> <VAR=value>...: and nothing is reported
  local limit=$2
  begin "$1" "${@:3}"
  wait_for starts 1
  expect grep -qx "$limit" "$HOME/limit"
  expect test ! -s "$tmp/out"
  end
}
limit_is "the GitHub watcher reviews a diff of up to 400000 bytes by default" 400000
limit_is "an empty diff limit in the reviewer's settings is the default too" 400000 GITHUB_REVIEW_MAX_DIFF_BYTES=
limit_is "the GitHub watcher takes another diff limit from the reviewer's settings" 250000 \
  GITHUB_REVIEW_MAX_DIFF_BYTES=250000
limit_is "a diff limit reaches the GitHub watcher without its leading zeros" 250000 \
  GITHUB_REVIEW_MAX_DIFF_BYTES=0250000

for value in 400k 0 -1 "4 00"; do
  begin "a diff limit of \"$value\" is reported and replaced by the default" GITHUB_REVIEW_MAX_DIFF_BYTES="$value"
  wait_for starts 1
  expect grep -qx 400000 "$HOME/limit"
  expect grep -q "GITHUB_REVIEW_MAX_DIFF_BYTES=\"$value\" is not a whole number above 0" "$tmp/out"
  end
done

echo '{"enabled": tru' > "$config"
begin "a broken configuration is left to the GitHub watcher to report"
wait_for starts 1
end
