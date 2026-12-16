#!/usr/bin/env bash
# ==============================================================================
# The Genie — One-Command New-Mac Transfer & Social Media Stack Bootstrapper
# ==============================================================================
# Works BOTH ways:
#   A) Standalone from an AirDropped/unzipped `social-media-setup/` skill folder
#      (bundles meta_ads_mcp.py, tiktok_ads_mcp.py, and social_oauth_setup.py!)
#   B) Inside a cloned `~/GMixStudio` repo (also rebuilds GMixStudio.app)
#
# ZERO plaintext secrets stored in git or the zip — all credentials are fetched
# at runtime from GCP Secret Manager (project: my-ai-project-516923).
#
# Usage (from unzipped AirDrop folder OR cloned repo):
#   bash ./scripts/bootstrap_new_mac.sh
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SKILL_SRC_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"

PROJECT_ID="${GCP_PROJECT_ID:-my-ai-project-516923}"
CLOUD_RUN_URL="${GENIE_RSVP_URL:-https://genie-marketing-engine-fqmwj3x4ba-uw.a.run.app}"
GOOGLE_EMAIL="${USER_GOOGLE_EMAIL:-thegeniemusic@gmail.com}"
REPO_DIR="${GMIX_DIR:-$HOME/GMixStudio}"
GEMINI_CFG_DIR="$HOME/.gemini/config"
INSTALLED_SKILL_DIR="$GEMINI_CFG_DIR/skills/social-media-setup"
MCP_CONFIG="$GEMINI_CFG_DIR/mcp_config.json"

echo "=== [1/7] Checking Homebrew & Installing Core CLI Tools ==="
if ! command -v brew >/dev/null 2>&1; then
  echo "Homebrew not found. Install Homebrew first from https://brew.sh and re-run."
  exit 1
fi

BREW_PKGS=(uv jq gh opentofu yt-dlp ffmpeg imagemagick)
if [[ -d "$REPO_DIR/.git" ]]; then
  BREW_PKGS+=(zig)
fi
for pkg in "${BREW_PKGS[@]}"; do
  if ! brew list "$pkg" >/dev/null 2>&1; then
    echo "  -> Installing $pkg..."
    brew install "$pkg"
  else
    echo "  [OK] $pkg already installed"
  fi
done

if ! command -v gcloud >/dev/null 2>&1; then
  echo "  -> Installing gcloud-cli..."
  brew install --cask gcloud-cli
else
  echo "  [OK] gcloud already installed"
fi

echo ""
echo "=== [2/7] Authenticating Google Cloud ($PROJECT_ID) ==="
ACTIVE_ACCT="$(gcloud auth list --filter=status:ACTIVE --format='value(account)' 2>/dev/null || true)"
if [[ -z "$ACTIVE_ACCT" ]]; then
  echo "  -> Opening browser for gcloud login ($GOOGLE_EMAIL)..."
  gcloud auth login
else
  echo "  [OK] gcloud active account: $ACTIVE_ACCT"
fi
gcloud config set project "$PROJECT_ID" >/dev/null
if [[ ! -f "$HOME/.config/gcloud/application_default_credentials.json" ]]; then
  echo "  -> Setting up Application Default Credentials..."
  gcloud auth application-default login
else
  echo "  [OK] gcloud ADC present"
fi

echo ""
echo "=== [3/7] Installing Global social-media-setup Skill & Bundled Custom MCPs ==="
mkdir -p "$GEMINI_CFG_DIR/skills"
if [[ "$SKILL_SRC_DIR" != "$INSTALLED_SKILL_DIR" ]]; then
  rm -rf "$INSTALLED_SKILL_DIR"
  cp -R "$SKILL_SRC_DIR" "$INSTALLED_SKILL_DIR"
  rm -rf "$INSTALLED_SKILL_DIR/mcp/.venv"
fi
chmod +x "$INSTALLED_SKILL_DIR/scripts/bootstrap_new_mac.sh" \
         "$INSTALLED_SKILL_DIR/scripts/social_oauth_setup.py" \
         "$INSTALLED_SKILL_DIR/mcp/meta_ads_mcp.py" \
         "$INSTALLED_SKILL_DIR/mcp/tiktok_ads_mcp.py"
echo "  [OK] Installed global skill -> $INSTALLED_SKILL_DIR"

# Prefer ~/GMixStudio/mcp if full repo is cloned; otherwise run standalone from skill folder!
if [[ -f "$REPO_DIR/mcp/meta_ads_mcp.py" && -f "$REPO_DIR/mcp/tiktok_ads_mcp.py" ]]; then
  MCP_DIR="$REPO_DIR/mcp"
  OAUTH_SCRIPT="$REPO_DIR/scripts/social_oauth_setup.py"
  echo "  [OK] Using cloned repo MCP directory: $MCP_DIR"
else
  MCP_DIR="$INSTALLED_SKILL_DIR/mcp"
  OAUTH_SCRIPT="$INSTALLED_SKILL_DIR/scripts/social_oauth_setup.py"
  echo "  [OK] Standalone mode — using bundled MCP directory: $MCP_DIR"
fi

echo ""
echo "=== [4/7] Creating Fast Local Python MCP Environment ==="
UV_BIN="$(command -v uv)"
UVX_BIN="$(command -v uvx)"
MCP_VENV="$MCP_DIR/.venv"
"$UV_BIN" venv "$MCP_VENV"
"$UV_BIN" pip install --python "$MCP_VENV/bin/python" mcp httpx
echo "  [OK] MCP venv ready at $MCP_VENV"

echo ""
echo "=== [5/7] Fetching Google Workspace OAuth Client From GCP Secret Manager ==="
GWS_CID="$(gcloud secrets versions access latest --secret=google-workspace-oauth-client-id --project="$PROJECT_ID" 2>/dev/null || true)"
GWS_CSEC="$(gcloud secrets versions access latest --secret=google-workspace-oauth-client-secret --project="$PROJECT_ID" 2>/dev/null || true)"
if [[ -n "$GWS_CID" && -n "$GWS_CSEC" ]]; then
  echo "  [OK] Retrieved Google Workspace OAuth client from GCP Secret Manager"
else
  echo "  [WARN] google-workspace-oauth-client-id/secret not found in Secret Manager; skipping google-workspace entry."
fi

echo ""
echo "=== [6/7] Writing ~/.gemini/config/mcp_config.json (Preserving Existing Servers) ==="
NPX_BIN="$(command -v npx || echo /opt/homebrew/bin/npx)"
NODE_BIN_DIR="$(dirname "$NPX_BIN")"

python3 - "$MCP_CONFIG" "$MCP_DIR" "$PROJECT_ID" "$UVX_BIN" "$NPX_BIN" "$NODE_BIN_DIR" "$GOOGLE_EMAIL" "$GWS_CID" "$GWS_CSEC" <<'PY'
import json, os, sys

cfg_path, mcp_dir, project_id, uvx_bin, npx_bin, node_dir, email, gws_cid, gws_csec = sys.argv[1:]
home = os.path.expanduser("~")

cfg = {"mcpServers": {}}
if os.path.exists(cfg_path):
    try:
        with open(cfg_path, "r", encoding="utf-8") as f:
            cfg = json.load(f)
    except Exception:
        cfg = {"mcpServers": {}}
cfg.setdefault("mcpServers", {})

cfg["mcpServers"]["salsa"] = {
    "command": npx_bin,
    "args": ["-y", "mcp-remote", "https://cloud.salsas.io/mcp"],
    "env": {"PATH": f"{node_dir}:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"},
}

cfg["mcpServers"]["meta-ads"] = {
    "command": os.path.join(mcp_dir, ".venv", "bin", "python"),
    "args": [os.path.join(mcp_dir, "meta_ads_mcp.py")],
    "env": {
        "GCP_PROJECT_ID": project_id,
        "PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin",
    },
}

cfg["mcpServers"]["tiktok-ads"] = {
    "command": os.path.join(mcp_dir, ".venv", "bin", "python"),
    "args": [os.path.join(mcp_dir, "tiktok_ads_mcp.py")],
    "env": {
        "GCP_PROJECT_ID": project_id,
        "PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin",
    },
}

if gws_cid and gws_csec:
    cfg["mcpServers"]["google-workspace"] = {
        "command": uvx_bin,
        "args": ["workspace-mcp", "--single-user", "--tools", "gmail", "drive"],
        "env": {
            "USER_GOOGLE_EMAIL": email,
            "GOOGLE_OAUTH_CLIENT_ID": gws_cid,
            "GOOGLE_OAUTH_CLIENT_SECRET": gws_csec,
            "OAUTHLIB_INSECURE_TRANSPORT": "1",
            "ALLOWED_FILE_DIRS": f"{home}/Documents:{home}/Downloads:{home}/Desktop",
        },
    }

with open(cfg_path, "w", encoding="utf-8") as f:
    json.dump(cfg, f, indent=2)
os.chmod(cfg_path, 0o600)
print(f"  [OK] Updated {cfg_path} (chmod 600)")
PY

mkdir -p "$HOME/.gmixstudio"
chmod 700 "$HOME/.gmixstudio"
cat > "$HOME/.gmixstudio/marketing.json" <<EOF
{
  "project_id": "$PROJECT_ID",
  "service_url": "$CLOUD_RUN_URL"
}
EOF
chmod 600 "$HOME/.gmixstudio/marketing.json"
echo "  [OK] Wrote zero-secret ~/.gmixstudio/marketing.json"

echo ""
echo "=== [7/7] Optional App Build & Live Verification ==="
if [[ -x "$REPO_DIR/scripts/build_and_bundle.sh" ]]; then
  bash "$REPO_DIR/scripts/build_and_bundle.sh" || echo "  [WARN] GMixStudio.app build skipped"
fi

python3 "$OAUTH_SCRIPT" --project "$PROJECT_ID" --status || true

echo ""
echo "=============================================================================="
echo " TRANSFER COMPLETE!"
echo " Installed:"
echo "   - Global Skill:  $INSTALLED_SKILL_DIR"
echo "   - Custom MCPs:   $MCP_DIR (meta-ads + tiktok-ads)"
echo "   - MCP Config:    $MCP_CONFIG (salsa, google-workspace, meta-ads, tiktok-ads)"
echo " Next steps on this Mac:"
echo "   1. Open Orca (/Applications/Orca.app) — all 4 MCPs + skill load automatically."
echo "   2. Approve the 1-click browser OAuth prompts for Salsa & Gmail on first use."
echo "   3. (Optional) Clone full repo for GMixStudio.app + Tour Video Studio:"
echo "      git clone https://github.com/thegeniemusic/genie-studio.git ~/GMixStudio"
echo "=============================================================================="
