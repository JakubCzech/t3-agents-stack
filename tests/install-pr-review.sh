#!/usr/bin/env bash
# Tests for reviewer/bin/install-pr-review with a local repository and a stub gh: no network, no logins.
# Usage: tests/install-pr-review.sh   (exit 0 when every case passes)
set -euo pipefail
here=$(cd "$(dirname "$0")/.." && pwd)
script=$here/reviewer/bin/install-pr-review
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
fails=0

ok() { echo "ok   $1"; }
fail() { echo "FAIL $1"; fails=$((fails + 1)); }
commit() { git -C "$work/up" -c user.name=t -c user.email=t@t commit -q "$@"; }

# Upstream: main (v1) and dev with an install.sh that records the installed commit; "broken" has none.
git init -q -b main "$work/up"
cat >"$work/up/install.sh" <<'EOF'
#!/bin/sh
git -C "$(dirname "$0")" rev-parse --short HEAD >"$HOME/installed"
EOF
chmod +x "$work/up/install.sh"
git -C "$work/up" add install.sh && commit -m one && git -C "$work/up" tag v1
git -C "$work/up" checkout -q -b dev && commit --allow-empty -m two
git -C "$work/up" checkout -q -b broken && git -C "$work/up" rm -q install.sh && commit -m broken
git -C "$work/up" checkout -q main
sha() { git -C "$work/up" rev-parse --short "$1"; }

mkdir -p "$work/bin" "$work/home"
cat >"$work/bin/gh" <<EOF
#!/bin/sh
case "\$1 \$2" in
  "auth status") exit 0 ;;
  "repo clone") dest=\$4; shift 5; [ -n "\${SLOW_CLONE:-}" ] && sleep 2; exec git clone "\$@" "file://$work/up" "\$dest" ;;
esac
exit 1
EOF
printf '#!/bin/sh\necho "pr-review stub"\n' >"$work/bin/pr-review"
chmod +x "$work/bin/gh" "$work/bin/pr-review"

run() { HOME=$work/home PATH=$work/bin:$PATH PR_REVIEW_REPO=o/r "$script" "$@" >"$work/out" 2>&1; }
installed() { cat "$work/home/installed" 2>/dev/null; }
checkout() { git -C "$work/home/src/pr-review" rev-parse --short HEAD 2>/dev/null; }
leftovers() { find "$work/home/src" -maxdepth 1 -name 'pr-review.*' ! -name 'pr-review.old' | wc -l; }

if run && [ "$(installed)" = "$(sha main)" ]; then ok "default branch"; else fail "default branch"; fi
if run dev && [ "$(installed)" = "$(sha dev)" ]; then ok "branch"; else fail "branch"; fi
if run v1 && [ "$(installed)" = "$(sha v1)" ]; then ok "tag"; else fail "tag"; fi

run dev
if ! run nope && [ "$(installed)" = "$(sha dev)" ] && [ "$(checkout)" = "$(sha dev)" ]; then
  ok "unknown name keeps the previous version"; else fail "unknown name keeps the previous version"; fi

if ! run broken && [ "$(checkout)" = "$(sha dev)" ] && [ "$(installed)" = "$(sha dev)" ]; then
  ok "a failed install restores and reinstalls the previous version"
else fail "a failed install restores and reinstalls the previous version"; fi

mkdir -p "$work/home/src/pr-review.old" && echo keep >"$work/home/src/pr-review.old/mine"
if run main && [ -f "$work/home/src/pr-review.old/mine" ]; then ok "pr-review.old is left alone"; else fail "pr-review.old is left alone"; fi

if [ "$(leftovers)" = 0 ]; then ok "no temporary directories left"; else fail "no temporary directories left"; fi

SLOW_CLONE=1 run dev &
first=$!
sleep 0.5
if ! run v1 && grep -q "another install-pr-review is running" "$work/out"; then
  ok "a second concurrent install is refused"; else fail "a second concurrent install is refused"; fi
wait "$first"
if [ "$(installed)" = "$(sha dev)" ] && [ "$(checkout)" = "$(sha dev)" ]; then
  ok "the running install finishes with what it was asked for"; else fail "the running install finishes with what it was asked for"; fi

if [ "$fails" != 0 ]; then echo "$fails case(s) failed"; exit 1; fi
echo "all cases passed"
