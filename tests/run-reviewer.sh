#!/usr/bin/env bash
# run-reviewer refuses a host where any process may mount in a user namespace, and warns when bwrap fails.
set -euo pipefail
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

# $1, $2: exit codes of the unshare and bwrap stubs. Output in $tmp/out; exit code 124 = still running.
run() {
  printf '#!/bin/sh\nexit %s\n' "$1" > "$tmp/unshare"
  printf '#!/bin/sh\nexit %s\n' "$2" > "$tmp/bwrap"
  chmod +x "$tmp/unshare" "$tmp/bwrap"
  rc=0
  env -u CODEARTIFACT_DOMAIN -u REVIEWER_IP PATH="$tmp:$PATH" \
    timeout 2 reviewer/bin/run-reviewer > "$tmp/out" 2>&1 || rc=$?
}
fail() { echo "FAIL $1 (exit $rc): $(cat "$tmp/out")"; exit 1; }

run 0 0
{ [ "$rc" = 1 ] && grep -q "refusing to start" "$tmp/out"; } || fail "open host is refused"
echo "ok   a host that lets every process mount is refused"
run 1 1
{ [ "$rc" = 124 ] && grep -q "bwrap does not work" "$tmp/out"; } || fail "missing bwrap profile warns"
echo "ok   a failing bwrap is reported and the container stays up"
run 1 0
{ [ "$rc" = 124 ] && [ ! -s "$tmp/out" ]; } || fail "restricted host starts"
echo "ok   a restricted host starts without a warning"
