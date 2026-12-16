#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SKILL_SRC="$REPO_DIR/skills/lab-slides-publish"
SKILL_NAME="lab-slides-publish"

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
  echo "Install uv (https://docs.astral.sh/uv/) and run: uv tool install '$REPO_DIR'" >&2
fi

if command -v slides-cli >/dev/null 2>&1; then
  echo ""
  echo "Checking slides-cli session:"
  slides-cli config show || true
fi

cat <<'EOF'

Done! Sign in once with your lab email (no static API tokens needed):
  slides-cli login        # Browser approval link (Tailscale-style Email OTP)
  slides-cli login --otp  # Pure terminal Email OTP prompt (for SSH / headless)

Then in any workspace and any new session, tell your agent:
  "把这个 HTML 上传到 lab slides，private" (or "--share alice,bob" / "team" / "public")
EOF
