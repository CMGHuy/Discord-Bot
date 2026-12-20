#!/usr/bin/env bash
# Pull a verified rebuild-from-zero set off the VM into backups/ (v120 section 2).
# Dev machine only (Git Bash). Reaches the VM solely through ssh-hetzner.sh, with
# the remote script piped over stdin.
#   bash scripts/ops/pull_backups.sh                  # normal pull
#   bash scripts/ops/pull_backups.sh --stable <name>  # fetch one pinned stable point
# Nothing here ever deletes under backups/market_data/ or backups/stable/.
# v265: at exit it tells the VM how the pull went (REMOTE mode mark).
# v265: after a passed pull it fetches v264's legacy archive once (backups/legacy/).
# backups/ is the MAIN worktree's, so a pull made from a worktree session
# survives that worktree being removed (SWINGBOT_BACKUPS_DIR overrides it).
set -euo pipefail
cd "$(dirname "$0")/../.."
SSH_HETZNER="${SSH_HETZNER:-E:/Documents/Private/Projects/Discord-Bot/scripts/ops/ssh-hetzner.sh}"

# The main worktree's root: the parent of git's common dir. Falls back to this
# checkout when git is unavailable or the result is not a directory.
resolve_main_root() {
  local m
  MAIN_ROOT="$(dirname "$(git rev-parse --path-format=absolute --git-common-dir 2>/dev/null)")" || MAIN_ROOT=""
  if [ -n "$MAIN_ROOT" ] && [ "$MAIN_ROOT" != "." ] && [ -d "$MAIN_ROOT" ]; then
    m="$MAIN_ROOT"
  else
    m="$PWD"
  fi
  MAIN_ROOT="$m"
}
resolve_main_root
B="${SWINGBOT_BACKUPS_DIR:-$MAIN_ROOT/backups}"
# PULL_STAMP is a test seam; a real run takes the UTC minute.
STAMP="${PULL_STAMP:-$(date -u +%Y-%m-%dT%H-%MZ)}"

# The VM-side script. Quoted heredoc: nothing expands locally. Arguments (mode,
# stamp or name, since) are plain words after `bash -s --`.
read -r -d '' REMOTE <<'REMOTE_EOF' || true
set -euo pipefail
cd /opt/swing-bot
MODE="$1"
ARG="${2:-}"
SINCE="${3:-0}"
case "$MODE" in
  stage)
    OUT="backups/outbox/$ARG"
    WORK="$(mktemp -d)"
    trap 'rm -rf "$WORK"' EXIT
    # An aborted earlier pull may have left an outbox folder (it holds a copy of .env).
    if [ -d backups/outbox ]; then
      find backups/outbox -mindepth 1 -maxdepth 1 -mmin +120 -exec rm -rf {} +
    fi
    # git runs as the checkout's owner: root gets "dubious ownership" and an empty sha.
    GIT_SHA="$(runuser -u deploy -- git rev-parse HEAD)"
    [ -n "$GIT_SHA" ] || { echo "pull_backups: could not read the git sha as deploy" >&2; exit 1; }
    mkdir -p backups/outbox
    chmod 700 backups/outbox
    # The stamp belongs to this caller: a folder already here is the leftover of a
    # killed pull in the same minute, never someone else's (v265 panel).
    rm -rf "$OUT"
    mkdir "$OUT"
    # </dev/null: this script itself arrives on stdin, so no child may read it.
    # --source pull: this run writes no backup_db status, so a daily pull can
    # never hide a dead 03:00 cron (v265).
    BACKUP_OUT="$(./scripts/ops/backup_db.sh --source pull </dev/null)"
    DUMP="$(printf '%s\n' "$BACKUP_OUT" | sed -n 's/^backup_db: wrote \(.*\) (.*)$/\1/p' | tail -n 1)"
    if [ -z "$DUMP" ] || [ ! -f "$DUMP" ]; then
      echo "pull_backups: could not find the dump backup_db.sh wrote ('$DUMP')" >&2
      exit 1
    fi
    cp "$DUMP" "$OUT/db.sql.gz"
    install -m 600 .env "$OUT/env"
    cp backups/deploys.jsonl "$OUT/deploys.jsonl"
    tail -n 1 backups/deploys.jsonl > "$WORK/deploy.json"
    # market_data is live: GNU tar exits 1 when a file changed while it was read.
    # Tolerate 1 only (verify hashes the finished tar); anything else fails.
    tar_rc=0
    find market_data -type f -newerct "@$SINCE" -printf '%P\0' | tar --null -C market_data -T - -cf "$OUT/market_data.tar" || tar_rc=$?
    if [ "$tar_rc" -le 1 ]; then
      [ "$tar_rc" -eq 0 ] || echo "pull_backups: tar exit 1 tolerated (a market_data file changed while read)" >&2
    else
      echo "pull_backups: tar failed with status $tar_rc" >&2
      exit "$tar_rc"
    fi
    find market_data -type f -printf '%s\t%P\n' > "$WORK/market_files.tsv"
    python3 scripts/ops/backup_manifest.py count-dump "$OUT/db.sql.gz" > "$WORK/rows.json"
    PGV="$(docker compose exec -T db psql -U swingbot -d swingbot -At -c 'SHOW server_version' </dev/null | tr -d '\r')"
    python3 scripts/ops/backup_manifest.py build "$OUT" --git-sha "$GIT_SHA" \
      --deploy-json "$WORK/deploy.json" --row-counts "$WORK/rows.json" --pg-version "$PGV" \
      --market-files "$WORK/market_files.tsv" --vm-epoch "$(date +%s)" >&2
    ;;
  stream)
    [ -n "$ARG" ] || exit 2
    tar czf - -C backups/outbox "$ARG" | base64 -w0
    ;;
  clean)
    [ -n "$ARG" ] || exit 2
    rm -rf "backups/outbox/$ARG"
    ;;
  stream-stable)
    [ -n "$ARG" ] || exit 2
    tar czf - -C "backups/stable/$ARG" . | base64 -w0
    ;;
  legacy-sum)
    # v265: v264's legacy archive, pulled once. One "<sha256> <name>" line per
    # backups/legacy/*.tar.gz; nothing (and success) when there is none.
    [ -d backups/legacy ] || exit 0
    for f in backups/legacy/*.tar.gz; do
      [ -f "$f" ] || continue
      printf '%s %s\n' "$(sha256sum < "$f" | cut -d' ' -f1)" "${f##*/}"
    done
    ;;
  legacy-stream)
    [ -n "$ARG" ] || exit 2
    [[ "$ARG" =~ ^[A-Za-z0-9._-]+\.tar\.gz$ ]] || exit 2
    [ -f "backups/legacy/$ARG" ] || exit 2
    base64 -w0 < "backups/legacy/$ARG"
    ;;
  mark)
    # v265: the PC reports its pull. ok <bytes> <manifest sha256> | fail <reason>.
    # ok writes LAST_PC_PULL and backups/status/pc_pull.json; fail writes only
    # LAST_PC_PULL_FAILED. Each marker goes through a temp file and mv.
    NOW="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
    case "$ARG" in
      ok)
        [[ "${3:-}" =~ ^[0-9]+$ ]] || exit 2
        [[ "${4:-}" =~ ^[0-9a-f]{64}$ ]] || exit 2
        printf '%s %s %s\n' "$NOW" "$3" "$4" > backups/.LAST_PC_PULL.tmp
        mv -f backups/.LAST_PC_PULL.tmp backups/LAST_PC_PULL
        bash scripts/ops/write_status.sh pc_pull ok "$3 $4"
        ;;
      fail)
        [[ "${3:-}" =~ ^[A-Za-z0-9._:=-]+$ ]] || exit 2
        printf '%s %s\n' "$NOW" "$3" > backups/.LAST_PC_PULL_FAILED.tmp
        mv -f backups/.LAST_PC_PULL_FAILED.tmp backups/LAST_PC_PULL_FAILED
        ;;
      *)
        exit 2
        ;;
    esac
    ;;
  *)
    echo "pull_backups: unknown remote mode '$MODE'" >&2
    exit 2
    ;;
esac
REMOTE_EOF

# remote <mode> [arg] [since]: run one mode on the VM. The script goes over
# stdin (an inline command through the wrapper would expand $(...) in WSL first).
remote() {
  printf '%s\n' "$REMOTE" | bash "$SSH_HETZNER" "bash -s -- $*"
}

iso_now() { date -u +%Y-%m-%dT%H:%M:%SZ; }

OUTBOX_DIRTY=0
PULL_STARTED=0
LOCK_HELD=0
PULL_OK=0
# v265: what mark_vm tells the VM. PULL_FAIL_REASON is the step in progress.
PULL_BYTES=""
PULL_MANIFEST_SHA=""
PULL_FAIL_REASON=""

# Record the local pull folder as failed: LAST_PULL first, then the rename
# (copy fallback for a Windows indexer lock). LAST_GOOD_PULL is never touched.
# $1 is the reason; the FAIL line goes to stderr so every abort path ends on one.
mark_pull_failed() {
  local d="$B/pulls/$STAMP"
  echo "$(iso_now) FAIL pulls/$STAMP.FAILED" > "$B/LAST_PULL"
  echo "pull_backups: FAIL ${1:-unknown} pulls/$STAMP.FAILED" >&2
  if mv "$d" "$d.FAILED" 2>/dev/null; then
    return 0
  fi
  if [ -e "$d.FAILED" ]; then
    echo "pull_backups: $d.FAILED already exists, not copying over it; inspect $d by hand" >&2
    return 1
  fi
  mkdir -p "$d.FAILED" && cp -r "$d/." "$d.FAILED/" && rm -rf "$d"
}

# The reason the VM records for a failed pull: "<step>:rc=<rc>", one plain word
# (it travels as an argument after `bash -s --`), at most 120 characters.
fail_reason() {
  printf '%s:rc=%s' "${PULL_FAIL_REASON:-unknown}" "$1" | tr -c 'A-Za-z0-9._:=-' '-' | cut -c1-120
}

# Tell the VM how this pull went (v265): LAST_PC_PULL and pc_pull.json after a
# verified pull, LAST_PC_PULL_FAILED with the reason otherwise, so the VM can
# tell "PC off" (nothing new) from "pull broken". Never changes the exit
# status. A --stable run or a refused rerun (PULL_STARTED=0) sends nothing.
mark_vm() {
  local status="$1" reason
  [ "$PULL_STARTED" = 1 ] || return 0
  if [ "$status" = 0 ] && [ "$PULL_OK" = 1 ]; then
    remote mark ok "$PULL_BYTES" "$PULL_MANIFEST_SHA" >/dev/null 2>&1 || echo "pull_backups: WARNING could not record the pull on the VM (LAST_PC_PULL)" >&2
  else
    reason="$(fail_reason "$status")"
    remote mark fail "$reason" >/dev/null 2>&1 || echo "pull_backups: WARNING could not record the failure on the VM (LAST_PC_PULL_FAILED $reason)" >&2
  fi
}

# Runs on every exit: a failed stream must never leave a copy of .env in the
# VM's outbox, and an unfinished local pull must never look like a good one.
# Only a normal pull that actually started may mark its own folder failed: a
# --stable run or a refused rerun never touches an earlier pull of the same minute.
# Re-raises the original status.
cleanup_outbox() {
  rc=$?
  if [ "$OUTBOX_DIRTY" = 1 ]; then
    remote clean "$STAMP" >/dev/null 2>&1 || echo "pull_backups: WARNING outbox/$STAMP may remain on the VM" >&2
    OUTBOX_DIRTY=0
  fi
  if [ "$PULL_STARTED" = 1 ] && [ "$PULL_OK" != 1 ] && [ -d "$B/pulls/$STAMP" ]; then
    mark_pull_failed "status $rc" || echo "pull_backups: WARNING could not mark $B/pulls/$STAMP failed" >&2
  elif [ "$PULL_STARTED" = 1 ] && [ "$PULL_OK" != 1 ]; then
    # Failed before any local folder existed (VM unreachable, stage failed): still say so.
    mkdir -p "$B"
    echo "$(iso_now) FAIL nothing-pulled" > "$B/LAST_PULL"
    echo "pull_backups: FAIL status $rc (nothing pulled)" >&2
  fi
  mark_vm "$rc"
  [ "$LOCK_HELD" = 1 ] && echo "pull_backups: finish pid=$$ rc=$rc"
  [ "$LOCK_HELD" = 1 ] && rmdir "$B/.pull.lock" 2>/dev/null
  exit "$rc"
}
trap cleanup_outbox EXIT

since_epoch() {
  local last=0
  if [ -f "$B/LAST_GOOD_PULL" ]; then
    last="$(awk '{print $3}' "$B/LAST_GOOD_PULL")"
  fi
  case "$last" in ''|*[!0-9]*) last=0 ;; esac
  if [ "$last" -gt 3600 ]; then echo $((last - 3600)); else echo 0; fi
}

# Report (never delete or fetch): local files the VM no longer has, VM files
# absent locally and VM files whose size differs from the local copy.
report_market() {
  python scripts/ops/backup_manifest.py report-market "$1/manifest.json" "$B/market_data"
}

# v264's legacy archive (backups/legacy/ on the VM, written once), pulled once
# (v265): keyed by its sha256, kept under $B/legacy outside the rotation that
# prune applies. Best effort: every problem is a WARNING and never changes the
# exit status; a bad download stays as <name>.partial (the next run overwrites it).
pull_legacy() {
  local sums sha name dest got
  PULL_FAIL_REASON=legacy
  if ! sums="$(remote legacy-sum)"; then
    echo "pull_backups: WARNING legacy: could not list the archive on the VM" >&2
    return 0
  fi
  if [ -z "$sums" ]; then
    echo "pull_backups: legacy: none on VM"
    return 0
  fi
  mkdir -p "$B/legacy" || { echo "pull_backups: WARNING legacy: cannot create $B/legacy" >&2; return 0; }
  while read -r sha name; do
    if ! [[ "$sha" =~ ^[0-9a-f]{64}$ && "$name" =~ ^[A-Za-z0-9._-]+\.tar\.gz$ ]]; then
      echo "pull_backups: WARNING legacy: ignoring an unexpected line from the VM" >&2
      continue
    fi
    dest="$B/legacy/$name"
    if [ -f "$dest" ] && [ "$(cat "$dest.sha256" 2>/dev/null)" = "$sha" ]; then
      echo "pull_backups: legacy: $name already held"
      continue
    fi
    if ! remote legacy-stream "$name" | base64 -d > "$dest.partial"; then
      echo "pull_backups: WARNING legacy: download of $name failed, left $dest.partial" >&2
      continue
    fi
    got="$(sha256sum < "$dest.partial" | cut -d' ' -f1)" || got=""   # a failed hash is the mismatch warning
    if [ "$got" != "$sha" ]; then
      echo "pull_backups: WARNING legacy: $name hash mismatch, left $dest.partial" >&2
      continue
    fi
    if ! mv -f "$dest.partial" "$dest" || ! printf '%s\n' "$sha" > "$dest.sha256"; then
      echo "pull_backups: WARNING legacy: could not store $dest" >&2
      continue
    fi
    echo "pull_backups: legacy: stored $name"
  done <<< "$sums"
  PULL_FAIL_REASON=finish
}

pull_stable() {
  local name="$1"
  if ! [[ "$name" =~ ^stable-[0-9]{4}-[0-9]{2}-[0-9]{2}(-[0-9]+)?$ ]]; then
    echo "pull_backups: bad stable name '$name'" >&2
    exit 2
  fi
  local dest="$B/stable/$name"
  if [ -e "$dest" ] || [ -e "$dest.partial" ]; then
    echo "pull_backups: $dest (or its .partial) already exists, refusing to overwrite; inspect it, then delete the .partial by hand" >&2
    exit 2
  fi
  mkdir -p "$dest.partial"
  if ! remote stream-stable "$name" | base64 -d | tar xzf - -C "$dest.partial"; then
    echo "pull_backups: stream failed, left $dest.partial; inspect it, then delete the .partial by hand" >&2
    exit 1
  fi
  if ! python scripts/ops/backup_manifest.py verify "$dest.partial"; then
    echo "pull_backups: verify failed, left $dest.partial for inspection" >&2
    exit 1
  fi
  if ! mv "$dest.partial" "$dest" 2>/dev/null; then
    # A Windows indexer/AV lock can block the rename: copy, then verify the copy.
    # The .partial is left in place (nothing is ever removed under backups/stable).
    if ! { mkdir -p "$dest" && cp -r "$dest.partial/." "$dest/"; }; then
      echo "pull_backups: could not move or copy $dest.partial; inspect $dest and the .partial, delete the .partial by hand" >&2
      exit 1
    fi
    if ! python scripts/ops/backup_manifest.py verify "$dest"; then
      echo "pull_backups: the copy at $dest failed verify; inspect it, delete the .partial by hand" >&2
      exit 1
    fi
    echo "pull_backups: rename blocked, copied instead; $dest.partial left in place, delete the .partial by hand"
  fi
  echo "pull_backups: stable point stored at $dest"
}

# One pull at a time on this PC: the scheduled task and a hand /backup-pull would
# otherwise run two dumps on the VM and race on LAST_GOOD_PULL and the prune. A lock
# folder older than three hours is the leftover of a killed run (the task is stopped
# at two hours) and is taken over. Taking the lock before PULL_STARTED keeps a refused
# run from writing any status. A refused run exits PULL_REFUSE_RC (default 2; the
# scheduled task sets 0, so a doubled task start is not a failed task). Each run that
# takes the lock logs "start pid=" and, on exit, "finish pid= rc=", so a run that died
# without finishing shows in pull_task.log as a start with no finish.
take_pull_lock() {
  mkdir -p "$B"
  [ -d "$B/.pull.lock" ] && find "$B/.pull.lock" -maxdepth 0 -mmin +180 -exec rm -rf {} + 2>/dev/null
  if ! mkdir "$B/.pull.lock" 2>/dev/null; then
    echo "pull_backups: another pull is running ($B/.pull.lock), refusing (pid $$)" >&2
    exit "${PULL_REFUSE_RC:-2}"
  fi
  LOCK_HELD=1
  echo "pull_backups: start pid=$$ stamp=$STAMP"
}

# A pull killed mid-run (the task's two-hour limit stops bash without its EXIT trap)
# leaves pulls/<stamp> newer than the last good pull. Mark those failed so they never
# count towards --keep or pass for a restore set.
mark_unfinished_pulls() {
  local last name d
  [ -f "$B/LAST_GOOD_PULL" ] || return 0
  last="$(awk '{print $2}' "$B/LAST_GOOD_PULL")"
  last="${last#pulls/}"
  [ -n "$last" ] || return 0
  for d in "$B"/pulls/*/; do
    [ -d "$d" ] || continue
    name="$(basename "$d")"
    case "$name" in *.FAILED) continue ;; esac
    if [[ "$name" > "$last" ]] && [ ! -e "$B/pulls/$name.FAILED" ]; then
      mv "${d%/}" "$B/pulls/$name.FAILED" && echo "pull_backups: unfinished pulls/$name marked FAILED" >&2
    fi
  done
}

pull_normal() {
  local since pull_dir vm_epoch added missing_out missing_count
  take_pull_lock
  mark_unfinished_pulls
  since="$(since_epoch)"
  pull_dir="$B/pulls/$STAMP"
  if [ -e "$pull_dir" ] || [ -e "$pull_dir.FAILED" ]; then
    echo "pull_backups: $pull_dir (or its .FAILED) already exists for this minute, refusing; wait a minute and rerun" >&2
    exit 2
  fi
  mkdir -p "$B/pulls" "$B/market_data"
  PULL_STARTED=1
  OUTBOX_DIRTY=1
  PULL_FAIL_REASON=stage
  remote stage "$STAMP" "$since"
  PULL_FAIL_REASON=stream
  remote stream "$STAMP" | base64 -d | tar xzf - -C "$B/pulls/"
  remote clean "$STAMP" >/dev/null && OUTBOX_DIRTY=0

  PULL_FAIL_REASON=verify
  if ! python scripts/ops/backup_manifest.py verify "$pull_dir"; then
    mark_pull_failed "verify failed"
    exit 1
  fi
  # stdin, not a path: sha256sum escapes a name holding a backslash.
  PULL_MANIFEST_SHA="$(sha256sum < "$pull_dir/manifest.json" | cut -d' ' -f1)"

  PULL_FAIL_REASON=extract
  # --force-local: an absolute drive path (E:/...) would be read as host:file.
  added="$(tar --force-local -tf "$pull_dir/market_data.tar" | wc -l | tr -d ' ')"
  tar --force-local -xf "$pull_dir/market_data.tar" -C "$B/market_data"
  vm_epoch="$(python -c 'import json,sys; print(json.load(open(sys.argv[1]))["vm_epoch"])' "$pull_dir/manifest.json")"
  missing_out="$(report_market "$pull_dir")"
  missing_count="$(printf '%s\n' "$missing_out" | sed -n 's/^MISSING_COUNT=//p')"
  printf '%s\n' "$missing_out" | grep -v '^MISSING_COUNT=' || true
  echo "$(iso_now) PASS pulls/$STAMP" > "$B/LAST_PULL"
  echo "$(iso_now) pulls/$STAMP $vm_epoch" > "$B/LAST_GOOD_PULL"
  PULL_OK=1
  PULL_FAIL_REASON=finish
  python scripts/ops/backup_manifest.py prune "$B" --keep 10
  PULL_BYTES="$(du -sb "$pull_dir" | cut -f1)"
  echo "pull_backups: PASS $pull_dir bytes=$PULL_BYTES files_added=$added missing_on_vm=$missing_count"
}

if [ "${1:-}" = "--stable" ]; then
  [ -n "${2:-}" ] || { echo "usage: pull_backups.sh [--stable <name>]" >&2; exit 2; }
  pull_stable "$2"
else
  pull_normal
  pull_legacy
fi
