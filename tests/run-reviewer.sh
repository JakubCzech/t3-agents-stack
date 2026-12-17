#!/usr/bin/env bash
# run-reviewer refuses a host whose AppArmor does not keep mounts to bwrap, and warns when bwrap fails.
set -euo pipefail
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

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
chmod +x "$tmp"/*

# check <description> <exit code> <output pattern, empty = no output> <VAR=value>...  (exit 124 = still running)
check() {
  local what=$1 want=$2 pattern=$3 rc=0
  shift 3
  env -u CODEARTIFACT_DOMAIN -u REVIEWER_IP PATH="$tmp:$PATH" USERNS=1 UNCONFINED=1 UNSHARE=1 BWRAP=0 "$@" \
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
