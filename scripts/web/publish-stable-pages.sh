#!/usr/bin/env bash
# Publish an immutable snapshot first, then the stable alias. Signed release
# provenance and exact-source WASM/Chromium qualification are mandatory upstream.
set -Eeuo pipefail
publisher="$(realpath "$(dirname "${BASH_SOURCE[0]}")/publish_owned_paths.py")"
[[ "$#" == 4 || "$#" == 5 ]]
artifact_mode=false
if [[ "$#" == 5 ]]; then artifact_mode=true; fi
site="$(realpath "$1")"
pages="$(realpath "$2")"
tag="$3"
source_sha="$4"
release_sha="${5:-$source_sha}"
test -n "$GH_TOKEN"
test -n "$GITHUB_REPOSITORY"
test -n "$PAGES_BASE"
[[ "$tag" =~ ^v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$ ]]
[[ "$source_sha" =~ ^[a-f0-9]{40}$ ]]
[[ "$release_sha" =~ ^[a-f0-9]{40}$ ]]
test "$(tr -d '\r\n' < "$site/source-sha.txt")" = "$source_sha"
# Repeat signed-tag verification immediately before the public mutation, not
# just prior to the potentially expensive native/WASM/Chromium build.
test "$(gh api "repos/$GITHUB_REPOSITORY/git/ref/tags/$tag" --jq .object.type)" = tag
tag_object="$(gh api "repos/$GITHUB_REPOSITORY/git/ref/tags/$tag" --jq .object.sha)"
test "$(gh api "repos/$GITHUB_REPOSITORY/git/tags/$tag_object" --jq .object.sha)" = "$release_sha"
test "$(gh api "repos/$GITHUB_REPOSITORY/git/tags/$tag_object" --jq .verification.verified)" = true
test "$(gh release view "$tag" --repo "$GITHUB_REPOSITORY" --json isDraft,isPrerelease --jq '[.isDraft,.isPrerelease] | tostring')" = '[false,false]'

git -C "$pages" config user.name 'github-actions[bot]'
git -C "$pages" config user.email '41898282+github-actions[bot]@users.noreply.github.com'
git -C "$pages" diff --quiet
test -z "$(git -C "$pages" diff --cached --name-only)"
test "$(git -C "$pages" rev-parse HEAD)" = "$(git -C "$pages" rev-parse refs/heads/gh-pages)"

# Stable publication reads the complete version inventory. Treat the entire
# Playground tree as owned; Docs, homepage and PR previews remain independent.
promotion_reviewed=""
commit_push() {
  local title="$1" base reviewed remote
  base="$(git -C "$pages" rev-parse HEAD)"
  if ! git -C "$pages" diff --cached --quiet; then
    git -C "$pages" diff --cached --check -- playground/versions.json playground/stable-release.json
    git -C "$pages" commit -m "$title"
  fi
  reviewed="$(git -C "$pages" rev-parse HEAD)"
  if [[ "${promoted:-false}" == true ]]; then
    promotion_reviewed="$reviewed"
  fi
  remote="$(python3 "$publisher" --repo "$pages" --base "$base" --reviewed "$reviewed" --path playground)"
  git -C "$pages" reset --hard "$remote"
  echo "Confirmed reviewed Playground tree at $remote"
}

# A GITHUB_TOKEN branch push does not reliably schedule Pages deployment.
# First observe an existing Pages run for the exact pushed SHA. Request one
# legacy build only when no run appears (or all observed runs were cancelled).
# This avoids racing the built-in deployment and tolerates duplicate cancelled
# runs as long as an exact-SHA success is eventually recorded.
wait_for_pages() {
  local target_sha="$1" deadline fallback_after status last_status="" runs remote target_tree
  target_tree="$(git -C "$pages" rev-parse "$target_sha:playground")"
  local fallback_requested=false
  deadline=$((SECONDS + 900))
  fallback_after=$((SECONDS + 75))
  while (( SECONDS < deadline )); do
    if runs="$(gh api "repos/$GITHUB_REPOSITORY/actions/runs?branch=gh-pages&per_page=100")"; then
      if ! status="$(printf '%s' "$runs" |
          python3 source/scripts/web/pages-deployment-status.py --sha "$target_sha")"; then
        echo "::error::Malformed Pages Actions evidence for source $target_sha" >&2
        return 1
      fi
      if [[ "$status" != "$last_status" ]]; then
        echo "Pages deployment for $target_sha: $status"
        last_status="$status"
      fi
      case "$status" in
        success) return 0 ;;
        failed)
          echo "::error::Pages deployment for $target_sha failed; inspect exact-SHA Actions runs" >&2
          return 1
          ;;
        absent|cancelled)
          git -C "$pages" fetch --no-tags origin gh-pages
          remote="$(git -C "$pages" rev-parse FETCH_HEAD)"
          test "$(git -C "$pages" rev-parse "$remote:playground")" = "$target_tree"
          if [[ "$remote" != "$target_sha" ]]; then
            target_sha="$remote"
            last_status=""
            continue
          fi
          if [[ "$fallback_requested" == false ]] && (( SECONDS >= fallback_after )); then
            echo "::notice::No usable Pages deployment for $target_sha after 75s; requesting one legacy build"
            if ! gh api --method POST "repos/$GITHUB_REPOSITORY/pages/builds" >/dev/null; then
              echo "::error::Legacy Pages fallback build request failed for $target_sha" >&2
              return 1
            fi
            fallback_requested=true
          fi
          ;;
        active) ;;
        *)
          echo "::error::Unknown Pages deployment state: $status" >&2
          return 1
          ;;
      esac
    else
      echo "::warning::Pages Actions API unavailable for $target_sha; retrying"
    fi
    sleep 10
  done
  echo "::error::Timed out waiting for successful Pages deployment of $target_sha; last=$last_status fallback_requested=$fallback_requested" >&2
  return 1
}

check_live() {
  local url="$1" sha="$2" file expected got matched
  matched=false
  for _ in $(seq 1 18); do
    if curl --fail --location --silent --show-error --max-time 15 \
       -H 'Cache-Control: no-cache' "$url/source-sha.txt?v=$sha" \
       -o "$RUNNER_TEMP/playground-live-sha" &&
       [[ "$(tr -d '\r\n' < "$RUNNER_TEMP/playground-live-sha")" == "$sha" ]]; then
      matched=true
      break
    fi
    sleep 10
  done
  test "$matched" = true
  if [[ "$artifact_mode" == true ]]; then
    python3 source/scripts/web/verify_public_browser_assets.py "$site" "$url" "$sha"
    return
  fi
  for file in index.html app.js worker.js pkg/quprs_web_bg.wasm engines/gpmc.wasm; do
    curl --fail --location --silent --show-error --max-time 35 \
      -H 'Cache-Control: no-cache' "$url/$file?v=$sha" \
      -o "$RUNNER_TEMP/playground-live-asset"
    expected="$(sha256sum "$site/$file" | cut -d' ' -f1)"
    got="$(sha256sum "$RUNNER_TEMP/playground-live-asset" | cut -d' ' -f1)"
    test "$got" = "$expected"
  done
}

# A failed snapshot never changes the public stable root.
python3 source/scripts/web/stage-versioned-pages.py snapshot \
  "$site" "$pages" --tag "$tag" --sha "$source_sha"
commit_push "site: stage immutable Playground $tag"
wait_for_pages "$(git -C "$pages" rev-parse HEAD)"
check_live "$PAGES_BASE/playground/$tag" "$source_sha"

before_alias="$(git -C "$pages" rev-parse HEAD)"
previous_sha=""
if [[ -f "$pages/playground/source-sha.txt" ]]; then
  previous_sha="$(tr -d '\r\n' < "$pages/playground/source-sha.txt")"
fi
promoted=false

rollback() {
  local failure=$?
  trap - ERR
  if [[ "$promoted" == true ]]; then
    # Replay the inverse transition only while the owned tree is exactly the
    # reviewed promotion (or already rolled back). Preserve sibling updates.
    local remote
    if [[ -n "$promotion_reviewed" && "$promotion_reviewed" != "$before_alias" ]] &&
       remote="$(python3 "$publisher" --repo "$pages" --base "$promotion_reviewed" \
         --reviewed "$before_alias" --path playground)"; then
      git -C "$pages" reset --hard "$remote"
      if wait_for_pages "$remote"; then
        echo "Rollback tree deployed: $remote" >> "$GITHUB_STEP_SUMMARY"
      else
        echo "::error::Rollback tree pushed but deployment was not confirmed" >&2
      fi
      if [[ -n "$previous_sha" ]]; then
        echo "Prior source SHA: $previous_sha" >> "$GITHUB_STEP_SUMMARY"
      fi
    else
      echo "::error::Could not safely roll back the reviewed Playground tree" >&2
    fi
  fi
  exit "$failure"
}
trap rollback ERR

python3 source/scripts/web/stage-versioned-pages.py promote \
  "$site" "$pages" --tag "$tag" --sha "$source_sha"
if ! git -C "$pages" diff --cached --quiet; then
  # Arm rollback before commit/push. A push may succeed even when a subsequent
  # confirmation API call fails; the remote equality guard prevents false undo.
  promoted=true
  commit_push "site: promote validated Playground $tag"
  wait_for_pages "$(git -C "$pages" rev-parse HEAD)"
fi
current="$(python3 - "$pages/playground/stable-release.json" <<'PY'
import json,sys
print(json.load(open(sys.argv[1]))['version'])
PY
)"
stable_sha="$(tr -d '\r\n' < "$pages/playground/source-sha.txt")"
# The root is a tiny redirect into the source-pinned version. A browser must
# never reuse unversioned JS or WASM assets from a different stable release.
matched=false
for _ in $(seq 1 18); do
  if curl --fail --location --silent --show-error --max-time 15 \
      -H 'Cache-Control: no-cache' \
      "$PAGES_BASE/playground/source-sha.txt?v=$stable_sha" \
      -o "$RUNNER_TEMP/stable-source-sha" &&
     [[ "$(tr -d '\r\n' < "$RUNNER_TEMP/stable-source-sha")" == "$stable_sha" ]] &&
     curl --fail --location --silent --show-error --max-time 15 \
      "$PAGES_BASE/playground/index.html?v=$stable_sha" \
      -o "$RUNNER_TEMP/stable-index.html" &&
     grep -Fq "href=\"./$current/\"" "$RUNNER_TEMP/stable-index.html"; then
    matched=true
    break
  fi
  sleep 10
done
test "$matched" = true
curl --fail --location --silent --show-error --max-time 20 \
 "$PAGES_BASE/playground/stable-release.json?v=$stable_sha" \
 -o "$RUNNER_TEMP/stable-release.json"
test "$(python3 - "$RUNNER_TEMP/stable-release.json" <<'PY'
import json,sys
print(json.load(open(sys.argv[1]))['version'])
PY
)" = "$current"
trap - ERR
echo "Immutable Playground $tag and stable alias $current verified." >> "$GITHUB_STEP_SUMMARY"
