#!/usr/bin/env bash
set -euo pipefail

SKILL_NAME="lab-slides-publish"
REPO_URL="${LAB_SLIDES_CLI_REPO:-https://github.com/AtomisticIntelligence/lab-slides-cli.git}"
SCRIPT_SOURCE="${BASH_SOURCE[0]:-}"
TMP_CLONE=""

cleanup() {
  if [[ -n "$TMP_CLONE" && -d "$TMP_CLONE" ]]; then
    rm -rf "$TMP_CLONE"
  fi
}
trap cleanup EXIT

REPO_DIR=""
if [[ -n "$SCRIPT_SOURCE" && -f "$SCRIPT_SOURCE" ]]; then
  CANDIDATE="$(cd "$(dirname "$SCRIPT_SOURCE")" && pwd)"
  if [[ -d "$CANDIDATE/skills/$SKILL_NAME" && -f "$CANDIDATE/pyproject.toml" ]]; then
    REPO_DIR="$CANDIDATE"
  fi
fi

if [[ -z "$REPO_DIR" ]]; then
  if ! command -v git >/dev/null 2>&1; then
    echo "Error: git is required when running install.sh remotely." >&2
    exit 1
  fi
  TMP_CLONE="$(mktemp -d "${TMPDIR:-/tmp}/lab-slides-cli.XXXXXX")"
  echo "[0/2] Cloning AtomisticIntelligence/lab-slides-cli ..."
  git clone --depth 1 "$REPO_URL" "$TMP_CLONE"
  REPO_DIR="$TMP_CLONE"
fi

SKILL_SRC="$REPO_DIR/skills/$SKILL_NAME"

echo "[1/2] Installing global Agent Skill ($SKILL_NAME)..."
for dest_root in "$HOME/.gemini/config/skills" "$HOME/.claude/skills" "$HOME/.agents/skills"; do
  mkdir -p "$dest_root"
  rm -rf "$dest_root/$SKILL_NAME"
  cp -R "$SKILL_SRC" "$dest_root/$SKILL_NAME"
  echo "  -> $dest_root/$SKILL_NAME"
done

echo "[2/2] Installing slides-cli..."
if command -v uv >/dev/null 2>&1; then
  # Remove legacy server-bundled package if previously installed so binaries do not clash
  uv tool uninstall lab-slides-gateway >/dev/null 2>&1 || true
  uv tool install --force --reinstall-package lab-slides-cli "$REPO_DIR"
elif command -v pipx >/dev/null 2>&1; then
  pipx uninstall lab-slides-gateway >/dev/null 2>&1 || true
  pipx install --force "$REPO_DIR"
else
  echo "Warning: neither 'uv' nor 'pipx' found on PATH; skipped installing slides-cli." >&2
  echo "Install uv (https://docs.astral.sh/uv/) and run: uv tool install git+$REPO_URL" >&2
fi

if command -v slides-cli >/dev/null 2>&1; then
  echo ""
  echo "Current slides-cli session:"
  slides-cli config show || true
fi

cat <<'EOF'

Done! Sign in once with your lab email (no static API tokens needed):
  slides-cli login        # Browser approval link (Tailscale-style Email OTP)
  slides-cli login --otp  # Pure terminal Email OTP prompt (for SSH / headless)

Then open any new session in any workspace and ask your agent:
  "Upload this HTML to lab slides as private [--share alice,bob]"
  (or "team" / "public")
EOF
