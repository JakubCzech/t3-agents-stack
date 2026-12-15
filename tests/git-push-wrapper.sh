#!/usr/bin/env bash
# The push wrapper with a stub git and a stub pr-review. No network and no real push.
# shellcheck disable=SC2016
set -euo pipefail
here=$(cd "$(dirname "$0")/.." && pwd)
wrapper=$here/bin/git
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
fails=0
ok() { echo "ok   $1"; }
fail() { echo "FAIL $1"; fails=$((fails + 1)); }
check() { if eval "$2"; then ok "$1"; else fail "$1"; fi; }

mkdir -p "$work/bin" "$work/home" "$work/repo"
export HOME=$work/home
export GIT_PUSH_WRAPPER_GIT=$work/bin/git
export GIT_STUB_LOG=$work/git.log
export GIT_STUB_PUSH=$work/pushed
export GIT_STUB_ROOT=$work/repo
export GIT_STUB_BRANCH=feature
export REVIEW_LOG=$work/review.log
export REVIEW_BODY=$'report\nVERDICT: APPROVE'
export REVIEW_CODE=0
export PATH=$work/bin:$PATH

cat >"$work/bin/git" <<'EOF'
#!/bin/bash
printf '%s\n' "$*" >> "${GIT_STUB_LOG:?}"
args=("$@")
i=0
while [[ $i -lt ${#args[@]} ]]; do
  case ${args[$i]} in
    -C|--git-dir|--work-tree|-c) i=$((i + 2));;
    -C*|--git-dir=*|--work-tree=*|-c*) i=$((i + 1));;
    --) i=$((i + 1)); break;;
    -*) i=$((i + 1));;
    *) break;;
  esac
done
case ${args[$i]:-} in
  rev-parse)
    if [[ " ${args[*]} " == *" --show-toplevel "* ]]; then
      printf '%s\n' "${GIT_STUB_ROOT:?}"
    elif [[ " ${args[*]} " == *" --absolute-git-dir "* ]]; then
      printf '%s\n' "${GIT_STUB_ROOT:?}/.git"
    elif [[ -n ${GIT_STUB_BRANCH_SHA:-} && " ${args[*]} " == *"refs/heads/${GIT_STUB_BRANCH}"* ]]; then
      printf '%s\n' "$GIT_STUB_BRANCH_SHA"
    elif [[ -n ${GIT_STUB_HEAD_FILE:-} && -f $GIT_STUB_HEAD_FILE ]]; then
      cat "$GIT_STUB_HEAD_FILE"
    elif [[ -n ${GIT_STUB_HEAD_SHA:-} && -f ${GIT_STUB_ROOT:?}/switched ]]; then
      printf '%s\n' "$GIT_STUB_HEAD_SHA"
    else
      printf '%s\n' "0123456789abcdef0123456789abcdef01234567"
    fi
    ;;
  symbolic-ref)
    [[ -n ${GIT_STUB_BRANCH:-} ]] || exit 1
    if [[ -n ${GIT_STUB_SWITCH_REF:-} && -f ${GIT_STUB_ROOT:?}/switched ]]; then
      printf '%s\n' "$GIT_STUB_SWITCH_REF"
    else
      printf '%s\n' "refs/heads/${GIT_STUB_BRANCH}"
      if [[ -n ${GIT_STUB_SWITCH_REF:-} ]]; then
        : >"${GIT_STUB_ROOT:?}/switched"
      fi
    fi
    ;;
  push) printf '%s\n' "$*" >> "${GIT_STUB_PUSH:?}";;
esac
exit 0
EOF
cat >"$work/bin/pr-review" <<'EOF'
#!/bin/bash
printf 'review\n' >> "${REVIEW_LOG:?}"
printf 'context %s\n' "${GIT_WORK_TREE:-}" >> "${REVIEW_LOG:?}"
report_sha=0123456789abcdef0123456789abcdef01234567
if [[ -n ${GIT_STUB_REPORT_SHA:-} ]]; then
  report_sha=$GIT_STUB_REPORT_SHA
elif [[ -f ${GIT_STUB_HEAD_FILE:-} ]]; then
  report_sha=$(head -n 1 "$GIT_STUB_HEAD_FILE")
elif sha=$(/usr/bin/git rev-parse --verify HEAD 2>/dev/null); then
  report_sha=$sha
fi
if [[ -n ${GIT_STUB_HEADER:-} ]]; then
  printf '%s\n' "$GIT_STUB_HEADER"
else
  printf 'Recenzja stub względem origin/main, commit %s, iteracja 1, tryb %s\n' "${report_sha:0:12}" "${GIT_STUB_REVIEW_MODE:-pełny}"
fi
if [[ -n ${GIT_STUB_ADVANCE:-} && -n ${GIT_STUB_HEAD_FILE:-} ]]; then
  printf '%s\n' "$GIT_STUB_ADVANCE" > "$GIT_STUB_HEAD_FILE"
fi
if [[ -n ${GIT_STUB_MOVE_BRANCH:-} ]]; then
  /usr/bin/git checkout -q -B other HEAD
  /usr/bin/git checkout -q feature
  /usr/bin/git -c user.email=a@example.com -c user.name=a commit -q --allow-empty -m B
  /usr/bin/git checkout -q other
fi
printf '%s\n' "${REVIEW_BODY:-}"
exit "${REVIEW_CODE:-0}"
EOF
chmod 755 "$work/bin/git" "$work/bin/pr-review" "$wrapper"

reset() {
  : >"$GIT_STUB_LOG"
  : >"$GIT_STUB_PUSH"
  : >"$REVIEW_LOG"
  GIT_STUB_BRANCH=feature
  REVIEW_BODY=$'report\nVERDICT: APPROVE'
  REVIEW_CODE=0
  rm -f "$HOME/.config/agents/push-once"
  unset GIT_STUB_ADVANCE GIT_STUB_MOVE_BRANCH GIT_STUB_REPORT_SHA \
    GIT_STUB_BRANCH_SHA GIT_STUB_SWITCH_REF GIT_STUB_HEAD_SHA GIT_STUB_REVIEW_MODE GIT_STUB_HEADER
  rm -f "$GIT_STUB_ROOT/switched"
}

reset
check "status does not run a review" \
  '"$wrapper" status && [ ! -s "$REVIEW_LOG" ] && [ ! -s "$GIT_STUB_PUSH" ]'
reset
check "an approved push of HEAD runs pr-review and then git" \
  '"$wrapper" -C "$work/repo" push -u origin HEAD && grep -qx review "$REVIEW_LOG" && grep -qx "context $GIT_STUB_ROOT" "$REVIEW_LOG" && grep -F -q "0123456789abcdef0123456789abcdef01234567^{commit}:refs/heads/feature" "$GIT_STUB_PUSH" && grep -F -q -- "--no-follow-tags" "$GIT_STUB_PUSH"'
reset
REVIEW_BODY=$'notes\nVERDICT: REQUEST_CHANGES'
REVIEW_CODE=1
check "request changes does not push" \
  '! "$wrapper" push origin feature && [ ! -s "$GIT_STUB_PUSH" ]'
reset
REVIEW_BODY=$'VERDICT: APPROVE'
REVIEW_CODE=2
check "approve text with a failing review does not push" \
  '! "$wrapper" push origin feature && [ ! -s "$GIT_STUB_PUSH" ]'
reset
REVIEW_BODY='looks good'
REVIEW_CODE=0
check "exit 0 without a verdict does not push" \
  '! "$wrapper" push origin feature && [ ! -s "$GIT_STUB_PUSH" ]'
reset
check "a push with no refspec is refused" \
  '! "$wrapper" push origin 2>"$work/err" && grep -q "no refspec" "$work/err" && [ ! -s "$REVIEW_LOG" ]'
reset
check "a delete is refused" \
  '! "$wrapper" push --delete origin feature 2>"$work/err" && grep -q "refusing --delete" "$work/err" && [ ! -s "$REVIEW_LOG" ]'
reset
check "a tag push is refused" \
  '! "$wrapper" push origin refs/tags/v1 2>"$work/err" && grep -q "covers HEAD" "$work/err" && [ ! -s "$GIT_STUB_PUSH" ]'
reset
check "tags option is refused" \
  '! "$wrapper" push --tags origin 2>"$work/err" && grep -q "refusing --tags" "$work/err"'
reset
GIT_STUB_BRANCH=main
check "the default branch is refused" \
  '! "$wrapper" push origin HEAD 2>"$work/err" && grep -q "default branch" "$work/err" && [ ! -s "$REVIEW_LOG" ]'
reset
check "a different branch than HEAD is refused" \
  '! "$wrapper" push origin other 2>"$work/err" && grep -q "covers HEAD" "$work/err"'
reset
check "dry-run does not review" \
  '"$wrapper" push --dry-run origin HEAD && [ ! -s "$REVIEW_LOG" ] && [ -s "$GIT_STUB_PUSH" ]'
reset
check "an unknown option in front of push is refused" \
  '! "$wrapper" --frobnicate push origin feature 2>"$work/err" && grep -q "cannot classify" "$work/err"'
reset
check "an unknown option on a non-push command is passed through" \
  '"$wrapper" --frobnicate status && [ ! -s "$REVIEW_LOG" ]'
reset
mkdir -p "$HOME/.config/agents"
printf 'origin feature\n' >"$HOME/.config/agents/push-once"
check "an operator file allows one push and is consumed" \
  '"$wrapper" push origin feature && [ ! -s "$REVIEW_LOG" ] && [ ! -e "$HOME/.config/agents/push-once" ] && [ -s "$GIT_STUB_PUSH" ]'
reset
printf 'origin feature\nextra\n' >"$HOME/.config/agents/push-once"
check "a second line does not skip the review" \
  '"$wrapper" push origin feature && [ -s "$REVIEW_LOG" ] && [ -f "$HOME/.config/agents/push-once" ]'
reset
GIT_STUB_BRANCH=
check "a detached HEAD is refused" \
  '! "$wrapper" push origin feature 2>"$work/err" && grep -q "not a branch" "$work/err"'
reset
check "the wrapper refuses to call itself" \
  '! GIT_PUSH_WRAPPER_GIT=$wrapper "$wrapper" status 2>"$work/err" && grep -q "itself" "$work/err"'
reset
check "a full refspec of the current branch is pushed after approval" \
  '"$wrapper" push origin refs/heads/feature:refs/heads/feature && [ -s "$REVIEW_LOG" ] && [ -s "$GIT_STUB_PUSH" ]'
reset
check "no-follow-tags stays in front of --" \
  '"$wrapper" push -- origin feature && grep -F -q -- "push --no-follow-tags --recurse-submodules=no -- origin 0123456789abcdef0123456789abcdef01234567^{commit}:refs/heads/feature" "$GIT_STUB_PUSH"'
reset
check "no-follow-tags stays in front of a later --" \
  '"$wrapper" push origin -- feature && grep -F -q -- "push --no-follow-tags --recurse-submodules=no origin -- 0123456789abcdef0123456789abcdef01234567^{commit}:refs/heads/feature" "$GIT_STUB_PUSH"'
reset
check "an on-demand submodule push is refused" \
  '! "$wrapper" push --recurse-submodules=on-demand origin feature 2>"$work/err" &&
   grep -q "submodule push is not reviewed" "$work/err" && [ ! -s "$REVIEW_LOG" ] && [ ! -s "$GIT_STUB_PUSH" ]'
reset
check "an on-demand submodule push with a separate value is refused" \
  '! "$wrapper" push --recurse-submodules on-demand origin feature 2>"$work/err" &&
   grep -q "submodule push is not reviewed" "$work/err" && [ ! -s "$GIT_STUB_PUSH" ]'
reset
check "an only submodule push is refused" \
  '! "$wrapper" push --recurse-submodules=only origin feature 2>"$work/err" &&
   grep -q "submodule push is not reviewed" "$work/err" && [ ! -s "$GIT_STUB_PUSH" ]'
reset
check "a check of submodules is still pushed" \
  '"$wrapper" push --recurse-submodules=check origin feature && grep -F -q -- "--recurse-submodules=check" "$GIT_STUB_PUSH" && ! grep -F -q -- "--recurse-submodules=no" "$GIT_STUB_PUSH"'
reset
check "no-recurse-submodules is still pushed" \
  '"$wrapper" push --no-recurse-submodules origin feature && grep -F -q -- "--no-recurse-submodules" "$GIT_STUB_PUSH" && ! grep -F -q -- "--recurse-submodules=no" "$GIT_STUB_PUSH"'
reset
check "git --exec-path is passed through" \
  '"$wrapper" --exec-path 2>"$work/err" && [ ! -s "$REVIEW_LOG" ] && grep -q -- "--exec-path" "$GIT_STUB_LOG" && [ ! -s "$work/err" ]'
reset
check "a signed push of the current branch is classified" \
  '"$wrapper" push --signed origin feature && [ -s "$REVIEW_LOG" ] && grep -F -q "0123456789abcdef0123456789abcdef01234567^{commit}:refs/heads/feature" "$GIT_STUB_PUSH"'
reset
printf '%s\n' "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa" >"$work/head"
export GIT_STUB_HEAD_FILE=$work/head GIT_STUB_ADVANCE=bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb
check "a HEAD change during review does not push" \
  '! "$wrapper" push origin feature 2>"$work/err" && grep -q "HEAD changed" "$work/err" && [ ! -s "$GIT_STUB_PUSH" ]'
unset GIT_STUB_HEAD_FILE GIT_STUB_ADVANCE
reset
mkdir -p "$HOME/.config/agents"
printf 'origin feature\n' >"$HOME/.config/agents/push-once"
check "only one of two parallel pushes skips review" \
  '"$wrapper" push origin feature >"$work/p1" 2>"$work/e1" & "$wrapper" push origin feature >"$work/p2" 2>"$work/e2" & wait &&
   [ "$(grep -c "^review$" "$REVIEW_LOG")" = 1 ] &&
   [ "$(cat "$work/e1" "$work/e2" | grep -c "one operator push")" = 1 ] &&
   [ "$(wc -l < "$GIT_STUB_PUSH")" = 2 ]'
pair=$(mktemp -d)
mkdir -p "$pair/A" "$pair/B"
/usr/bin/git -C "$pair/A" init -q -b feature
/usr/bin/git -C "$pair/B" init -q -b feature
/usr/bin/git -C "$pair/A" -c user.email=a@example.com -c user.name=a commit -q --allow-empty -m a
/usr/bin/git -C "$pair/B" -c user.email=b@example.com -c user.name=b commit -q --allow-empty -m b
reset
check "a git dir from another work tree is refused" \
  '! (cd "$pair/A" && GIT_PUSH_WRAPPER_GIT=/usr/bin/git "$wrapper" --git-dir="$pair/B/.git" push origin HEAD) 2>"$work/err" &&
   grep -q "do not match" "$work/err" && [ ! -s "$REVIEW_LOG" ]'
reset
check "an exported GIT_DIR from another repository is refused" \
  '! (cd "$pair/A" && GIT_DIR="$pair/B/.git" GIT_WORK_TREE="$pair/A" GIT_PUSH_WRAPPER_GIT=/usr/bin/git "$wrapper" push origin HEAD) 2>"$work/err" &&
   grep -q "do not match" "$work/err" && [ ! -s "$REVIEW_LOG" ]'
map=$(mktemp -d)
/usr/bin/git -C "$map" init -q --bare dst
mkdir -p "$map/src"
/usr/bin/git -C "$map/src" init -q -b feature
/usr/bin/git -C "$map/src" -c user.email=a@example.com -c user.name=a commit -q --allow-empty -m a
/usr/bin/git -C "$map/src" remote add origin "$map/dst"
/usr/bin/git -C "$map/src" tag feature
/usr/bin/git -C "$map/src" config remote.origin.push 'refs/heads/feature:refs/heads/main'
reset
check "push -u records the upstream of the reviewed commit" \
  '(cd "$map/src" && GIT_PUSH_WRAPPER_GIT=/usr/bin/git "$wrapper" push -u origin HEAD) &&
   [ "$(/usr/bin/git -C "$map/src" rev-parse --abbrev-ref --symbolic-full-name "@{upstream}")" = "origin/feature" ]'
reset
check "a configured push refspec cannot retarget the branch" \
  '(cd "$map/src" && GIT_PUSH_WRAPPER_GIT=/usr/bin/git "$wrapper" push origin feature) &&
   /usr/bin/git -C "$map/dst" show-ref --verify --quiet refs/heads/feature &&
   ! /usr/bin/git -C "$map/dst" show-ref --verify --quiet refs/heads/main'
tags=$(mktemp -d)
/usr/bin/git -C "$tags" init -q --bare dst
mkdir -p "$tags/src"
/usr/bin/git -C "$tags/src" init -q -b feature
/usr/bin/git -C "$tags/src" -c user.email=a@example.com -c user.name=a commit -q --allow-empty -m a
/usr/bin/git -C "$tags/src" -c user.email=a@example.com -c user.name=a tag -a v1 -m v1
/usr/bin/git -C "$tags/src" remote add origin "$tags/dst"
/usr/bin/git -C "$tags/src" config push.followTags true
reset
check "push.followTags does not publish an annotated tag" \
  '(cd "$tags/src" && GIT_PUSH_WRAPPER_GIT=/usr/bin/git "$wrapper" push origin feature) &&
   /usr/bin/git -C "$tags/dst" show-ref --verify --quiet refs/heads/feature &&
   ! /usr/bin/git -C "$tags/dst" show-ref --verify --quiet refs/tags/v1'
reset
check "a push after -- still runs and does not follow tags" \
  '(cd "$tags/src" && GIT_PUSH_WRAPPER_GIT=/usr/bin/git "$wrapper" push -- origin feature) &&
   /usr/bin/git -C "$tags/dst" show-ref --verify --quiet refs/heads/feature &&
   ! /usr/bin/git -C "$tags/dst" show-ref --verify --quiet refs/tags/v1'
reset
check "a quiet push still publishes the reviewed branch" \
  '(cd "$tags/src" && GIT_PUSH_WRAPPER_GIT=/usr/bin/git "$wrapper" push -q origin feature) &&
   /usr/bin/git -C "$tags/dst" show-ref --verify --quiet refs/heads/feature &&
   ! /usr/bin/git -C "$tags/dst" show-ref --verify --quiet refs/tags/v1'
reset
check "a quiet push after -- still publishes the reviewed branch" \
  '(cd "$tags/src" && GIT_PUSH_WRAPPER_GIT=/usr/bin/git "$wrapper" push --quiet -- origin feature) &&
   /usr/bin/git -C "$tags/dst" show-ref --verify --quiet refs/heads/feature'
aliasrepo=$(mktemp -d)
/usr/bin/git -C "$aliasrepo" init -q --bare dst
mkdir -p "$aliasrepo/src"
/usr/bin/git -C "$aliasrepo/src" init -q -b feature
/usr/bin/git -C "$aliasrepo/src" -c user.email=a@example.com -c user.name=a commit -q --allow-empty -m A
/usr/bin/git -C "$aliasrepo/src" remote add origin "$aliasrepo/dst"
alias_a=$(/usr/bin/git -C "$aliasrepo/src" rev-parse HEAD)
/usr/bin/git -C "$aliasrepo/src" push -q origin "${alias_a}^{commit}:refs/heads/refs/heads/feature"
/usr/bin/git -C "$aliasrepo/src" -c user.email=a@example.com -c user.name=a commit -q --allow-empty -m B
reset
check "a nested branch ref is not updated in place of the branch" \
  '! (cd "$aliasrepo/src" && GIT_PUSH_WRAPPER_GIT=/usr/bin/git "$wrapper" push -- origin feature) 2>"$work/err" &&
   grep -q "would update" "$work/err" &&
   ! /usr/bin/git -C "$aliasrepo/dst" show-ref --verify --quiet refs/heads/feature &&
   [ "$(/usr/bin/git -C "$aliasrepo/dst" rev-parse refs/heads/refs/heads/feature)" = "$alias_a" ]'
reset
check "a nested branch ref is not updated when -- is after the remote" \
  '! (cd "$aliasrepo/src" && GIT_PUSH_WRAPPER_GIT=/usr/bin/git "$wrapper" push origin -- feature) 2>"$work/err" &&
   grep -q "would update" "$work/err" &&
   [ "$(/usr/bin/git -C "$aliasrepo/dst" rev-parse refs/heads/refs/heads/feature)" = "$alias_a" ]'
reset
hookrepo=$(mktemp -d)
/usr/bin/git -C "$hookrepo" init -q --bare dst
mkdir -p "$hookrepo/src"
/usr/bin/git -C "$hookrepo/src" init -q -b feature
/usr/bin/git -C "$hookrepo/src" -c user.email=a@example.com -c user.name=a commit -q --allow-empty -m A
/usr/bin/git -C "$hookrepo/src" remote add origin "$hookrepo/dst"
mkdir -p "$hookrepo/src/.git/hooks"
cat >"$hookrepo/src/.git/hooks/pre-push" <<EOF
#!/bin/bash
while read -r local_ref local_sha remote_ref remote_sha; do
  printf '%s\n' "\$remote_ref" >> '$hookrepo/seen'
  exit 1
done
exit 0
EOF
chmod +x "$hookrepo/src/.git/hooks/pre-push"
reset
check "a project pre-push hook still sees the push record" \
  '! (cd "$hookrepo/src" && GIT_PUSH_WRAPPER_GIT=/usr/bin/git "$wrapper" push origin feature) &&
   [ "$(cat "$hookrepo/seen")" = "refs/heads/feature" ] &&
   ! /usr/bin/git -C "$hookrepo/dst" show-ref --verify --quiet refs/heads/feature'
reset
: >"$hookrepo/seen"
check "no-verify then verify still runs the project hook" \
  '! (cd "$hookrepo/src" && GIT_PUSH_WRAPPER_GIT=/usr/bin/git "$wrapper" push --no-verify --verify origin feature) &&
   [ "$(cat "$hookrepo/seen")" = "refs/heads/feature" ] &&
   ! /usr/bin/git -C "$hookrepo/dst" show-ref --verify --quiet refs/heads/feature'
rel=$(mktemp -d)
/usr/bin/git -C "$rel" init -q --bare dst
mkdir -p "$rel/src/sub"
/usr/bin/git -C "$rel/src" init -q -b feature
/usr/bin/git -C "$rel/src" -c user.email=a@example.com -c user.name=a commit -q --allow-empty -m A
rel_a=$(/usr/bin/git -C "$rel/src" rev-parse HEAD)
/usr/bin/git -C "$rel/src" remote add origin "$rel/dst"
/usr/bin/git -C "$rel/src" push -q origin "${rel_a}^{commit}:refs/heads/refs/heads/feature"
/usr/bin/git -C "$rel/src" -c user.email=a@example.com -c user.name=a commit -q --allow-empty -m B
reset
check "a relative TMPDIR does not skip the destination check" \
  '! (cd "$rel" && TMPDIR=. GIT_PUSH_WRAPPER_GIT=/usr/bin/git "$wrapper" -C "$rel/src" push origin feature) 2>"$work/err" &&
   grep -q "would update" "$work/err" &&
   ! /usr/bin/git -C "$rel/dst" show-ref --verify --quiet refs/heads/feature &&
   [ "$(/usr/bin/git -C "$rel/dst" rev-parse refs/heads/refs/heads/feature)" = "$rel_a" ]'
reset
mods=$(mktemp -d)
mkdir -p "$mods/sub/src" "$mods/super/src"
/usr/bin/git -C "$mods/sub" init -q --bare -b feature dst
/usr/bin/git -C "$mods/super" init -q --bare -b feature dst
/usr/bin/git -C "$mods/sub/src" init -q -b feature
/usr/bin/git -C "$mods/sub/src" -c user.email=a@example.com -c user.name=a commit -q --allow-empty -m A
/usr/bin/git -C "$mods/sub/src" remote add origin "$mods/sub/dst"
/usr/bin/git -C "$mods/sub/src" push -q origin feature
/usr/bin/git -C "$mods/super/src" init -q -b feature
/usr/bin/git -C "$mods/super/src" -c protocol.file.allow=always submodule add -q "$mods/sub/dst" sub
/usr/bin/git -C "$mods/super/src" -c user.email=a@example.com -c user.name=a commit -q -m superA
/usr/bin/git -C "$mods/super/src" remote add origin "$mods/super/dst"
/usr/bin/git -C "$mods/super/src" -c protocol.file.allow=always push -q origin feature
super_a=$(/usr/bin/git -C "$mods/super/dst" rev-parse refs/heads/feature)
/usr/bin/git -C "$mods/sub/src" -c user.email=a@example.com -c user.name=a commit -q --allow-empty -m B
mods_b=$(/usr/bin/git -C "$mods/sub/src" rev-parse HEAD)
/usr/bin/git -C "$mods/super/src/sub" fetch -q "$mods/sub/src" feature
/usr/bin/git -C "$mods/super/src/sub" checkout -q -B feature "$mods_b"
/usr/bin/git -C "$mods/super/src" add sub
/usr/bin/git -C "$mods/super/src" -c user.email=a@example.com -c user.name=a commit -q -m superB
/usr/bin/git -C "$mods/super/src" config push.recurseSubmodules on-demand
export mods_b super_a
reset
check "recurseSubmodules on-demand does not publish the superproject" \
  '! (cd "$mods/super/src" && GIT_PUSH_WRAPPER_GIT=/usr/bin/git "$wrapper" -c protocol.file.allow=always push origin feature) 2>"$work/err" &&
   grep -q "refusing to push submodules" "$work/err" &&
   [ "$(/usr/bin/git -C "$mods/super/dst" rev-parse refs/heads/feature)" = "$super_a" ] &&
   [ "$(/usr/bin/git -C "$mods/sub/dst" rev-parse refs/heads/feature)" != "$mods_b" ]'
reset
/usr/bin/git -C "$mods/super/src" config push.recurseSubmodules check
check "recurseSubmodules check rejects a missing submodule commit" \
  '! (cd "$mods/super/src" && GIT_PUSH_WRAPPER_GIT=/usr/bin/git "$wrapper" -c protocol.file.allow=always push origin feature) &&
   [ "$(/usr/bin/git -C "$mods/super/dst" rev-parse refs/heads/feature)" = "$super_a" ] &&
   [ "$(/usr/bin/git -C "$mods/sub/dst" rev-parse refs/heads/feature)" != "$mods_b" ]'
check "a relative TMPDIR in a subdirectory does not skip the destination check" \
  '! (cd "$rel/src/sub" && TMPDIR=. GIT_PUSH_WRAPPER_GIT=/usr/bin/git "$wrapper" push origin feature) 2>"$work/err" &&
   grep -q "would update" "$work/err" &&
   [ "$(/usr/bin/git -C "$rel/dst" rev-parse refs/heads/refs/heads/feature)" = "$rel_a" ]'
check "no-verify does not skip the destination check" \
  '! (cd "$aliasrepo/src" && GIT_PUSH_WRAPPER_GIT=/usr/bin/git "$wrapper" push --no-verify origin feature) 2>"$work/err" &&
   grep -q "would update" "$work/err" &&
   [ "$(/usr/bin/git -C "$aliasrepo/dst" rev-parse refs/heads/refs/heads/feature)" = "$alias_a" ]'
conn=$(mktemp -d)
/usr/bin/git -C "$conn" init -q --bare clean
/usr/bin/git -C "$conn" init -q --bare nested
mkdir -p "$conn/src"
/usr/bin/git -C "$conn/src" init -q -b feature
/usr/bin/git -C "$conn/src" -c user.email=a@example.com -c user.name=a commit -q --allow-empty -m A
conn_a=$(/usr/bin/git -C "$conn/src" rev-parse HEAD)
/usr/bin/git -C "$conn/src" -c user.email=a@example.com -c user.name=a commit -q --allow-empty -m B
conn_b=$(/usr/bin/git -C "$conn/src" rev-parse HEAD)
export conn_b
/usr/bin/git -C "$conn/src" remote add origin "$conn/clean"
/usr/bin/git -C "$conn/src" push -q "$conn/nested" "${conn_a}^{commit}:refs/heads/refs/heads/feature"
cat >"$conn/receive-pack" <<EOF
#!/bin/bash
count_file='$conn/count'
n=0
[[ -f \$count_file ]] && n=\$(cat "\$count_file")
n=\$((n + 1))
printf '%s\n' "\$n" > "\$count_file"
if [[ \$n -eq 1 ]]; then
  exec /usr/bin/git receive-pack '$conn/clean'
else
  exec /usr/bin/git receive-pack '$conn/nested'
fi
EOF
chmod +x "$conn/receive-pack"
reset
check "the destination is checked on the connection that updates" \
  '(cd "$conn/src" && GIT_PUSH_WRAPPER_GIT=/usr/bin/git "$wrapper" push --receive-pack="'"$conn/receive-pack"'" origin feature) &&
   [ "$(cat "$conn/count")" = 1 ] &&
   [ "$(/usr/bin/git -C "$conn/clean" rev-parse refs/heads/feature)" = "$conn_b" ] &&
   [ "$(/usr/bin/git -C "$conn/nested" rev-parse refs/heads/refs/heads/feature)" = "$conn_a" ]'
spoof=$(mktemp -d)
/usr/bin/git -C "$spoof" init -q --bare empty
/usr/bin/git -C "$spoof" init -q --bare nested
mkdir -p "$spoof/src"
/usr/bin/git -C "$spoof/src" init -q -b feature
/usr/bin/git -C "$spoof/src" -c user.email=a@example.com -c user.name=a commit -q --allow-empty -m A
spoof_a=$(/usr/bin/git -C "$spoof/src" rev-parse HEAD)
/usr/bin/git -C "$spoof/src" -c user.email=a@example.com -c user.name=a commit -q --allow-empty -m B
/usr/bin/git -C "$spoof/src" remote add origin "$spoof/empty"
/usr/bin/git -C "$spoof/src" push -q "$spoof/nested" "${spoof_a}^{commit}:refs/heads/refs/heads/feature"
cat >"$spoof/receive-pack" <<EOF
#!/bin/bash
exec /usr/bin/git receive-pack '$spoof/nested'
EOF
chmod +x "$spoof/receive-pack"
reset
check "a quiet push option value does not drop the receive-pack" \
  '! (cd "$spoof/src" && GIT_PUSH_WRAPPER_GIT=/usr/bin/git "$wrapper" push -o -q --receive-pack="'"$spoof/receive-pack"'" origin feature) 2>"$work/err" &&
   grep -q "would update" "$work/err" &&
   ! /usr/bin/git -C "$spoof/empty" show-ref --verify --quiet refs/heads/feature &&
   [ "$(/usr/bin/git -C "$spoof/nested" rev-parse refs/heads/refs/heads/feature)" = "$spoof_a" ]'
race=$(mktemp -d)
/usr/bin/git -C "$race" init -q --bare dst
mkdir -p "$race/src"
/usr/bin/git -C "$race/src" init -q -b feature
/usr/bin/git -C "$race/src" -c user.email=a@example.com -c user.name=a commit -q --allow-empty -m A
original=$(/usr/bin/git -C "$race/src" rev-parse HEAD)
export original
/usr/bin/git -C "$race/src" remote add origin "$race/dst"
reset
check "a review of another commit does not push" \
  '! (cd "$race/src" && GIT_STUB_REPORT_SHA=bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb GIT_PUSH_WRAPPER_GIT=/usr/bin/git "$wrapper" push origin feature) 2>"$work/err" &&
   grep -q "did not review" "$work/err" &&
   ! /usr/bin/git -C "$race/dst" show-ref --verify --quiet refs/heads/feature'
reset
REVIEW_BODY=$'Sugestia: , commit bbbbbbbbbbbb,\nVERDICT: APPROVE'
check "a commit id in the review body does not replace the header" \
  '"$wrapper" push origin feature && grep -F -q "0123456789abcdef0123456789abcdef01234567^{commit}:refs/heads/feature" "$GIT_STUB_PUSH"'
reset
REVIEW_BODY=$', commit 0123456789ab,\nVERDICT: APPROVE'
check "a commit id in the review body does not approve another header" \
  '! GIT_STUB_REPORT_SHA=bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb "$wrapper" push origin feature 2>"$work/err" &&
   grep -q "did not review" "$work/err" && [ ! -s "$GIT_STUB_PUSH" ]'
reset
REVIEW_BODY=$'Recenzja stub względem origin/main, commit 0123456789ab, iteracja 1, tryb pełny\nVERDICT: APPROVE'
check "two review headers do not push" \
  '! "$wrapper" push origin feature 2>"$work/err" &&
   grep -q "exactly one" "$work/err" && [ ! -s "$GIT_STUB_PUSH" ]'
reset
check "a header that repeats a commit id around another does not push" \
  '! GIT_STUB_HEADER="Recenzja stub względem origin/main, commit 0123456789ab, iteracja 1, commit bbbbbbbbbbbb, iteracja 1, commit 0123456789ab, iteracja 1, tryb pełny" "$wrapper" push origin feature 2>"$work/err" &&
   grep -q "exactly one" "$work/err" && [ ! -s "$GIT_STUB_PUSH" ]'
reset
check "an incremental review header is accepted" \
  'GIT_STUB_REVIEW_MODE=przyrostowy "$wrapper" push origin feature && [ -s "$GIT_STUB_PUSH" ]'
reset
check "a checkout of another branch before the commit is read does not push" \
  '! GIT_STUB_BRANCH_SHA=0123456789abcdef0123456789abcdef01234567 GIT_STUB_SWITCH_REF=refs/heads/other GIT_STUB_HEAD_SHA=bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb GIT_STUB_REPORT_SHA=bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb "$wrapper" push origin feature 2>"$work/err" &&
   grep -q "left" "$work/err" && [ ! -s "$GIT_STUB_PUSH" ]'
reset
export GIT_STUB_MOVE_BRANCH=1
check "a branch moved during review does not push the new commit" \
  '(cd "$race/src" && GIT_PUSH_WRAPPER_GIT=/usr/bin/git "$wrapper" push origin feature) &&
   [ "$(/usr/bin/git -C "$race/src" rev-parse refs/heads/feature)" != "$original" ] &&
   [ "$(/usr/bin/git -C "$race/dst" rev-parse refs/heads/feature)" = "$original" ]'
rm -rf "$pair" "$map" "$tags" "$aliasrepo" "$hookrepo" "$rel" "$mods" "$conn" "$spoof" "$race"

if [ "$fails" != 0 ]; then
  echo "$fails case(s) failed"
  exit 1
fi
echo "all cases passed"
