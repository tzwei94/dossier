#!/bin/bash
# Start the dedicated Dossier model server in the current user's macOS GUI session.
set -eu
umask 077

fail() { echo "Dossier model setup: $*" >&2; exit 1; }
[[ "$(uname -s)" == Darwin && "$(id -u)" != 0 ]] || fail "Run this as the signed-in macOS user."
command -v brew >/dev/null || fail "Homebrew is required."
formula="$(brew --prefix ollama)" || fail "Install the Homebrew ollama formula first."
binary="$formula/bin/ollama"
[[ -x "$binary" ]] || fail "Install the Homebrew ollama formula first."

label=local.dossier.ollama
domain="gui/$(id -u)"
target="$domain/$label"
agents="$HOME/Library/LaunchAgents"
plist="$agents/$label.plist"
model_home="$HOME/.private/dossier/ollama-home"
models="$HOME/Library/Application Support/Dossier/Ollama/models"
address=127.0.0.1:11435
model=qwen2.5:3b

launchctl print "$domain" >/dev/null 2>&1 || fail "Sign in to the macOS desktop before starting this LaunchAgent."
[[ ! -L "$plist" && ! -L "$model_home" ]] || fail "Refusing to use a linked LaunchAgent file or state directory."
mkdir -p "$agents" "$model_home" "$models"
chmod 0700 "$model_home"
candidate="$(mktemp "$agents/.$label.XXXXXXXX")"
trap 'rm -f "$candidate"' EXIT
/usr/bin/python3 - "$candidate" "$label" "$binary" "$address" "$model_home" "$models" <<'PY'
import plistlib, sys

path, label, binary, address, state, models = sys.argv[1:]
config = {
    "Label": label, "ProgramArguments": [binary, "serve"],
    "EnvironmentVariables": {
        "HOME": state, "OLLAMA_MODELS": models,
        "OLLAMA_HOST": address, "OLLAMA_NO_CLOUD": "1",
    },
    "RunAtLoad": True, "KeepAlive": True,
    "StandardOutPath": "/dev/null", "StandardErrorPath": "/dev/null",
    "Comment": "Managed by Dossier scripts/setup_local_model.sh",
}
with open(path, "wb") as stream:
    plistlib.dump(config, stream)
PY
/usr/bin/plutil -lint "$candidate" >/dev/null

loaded() { launchctl print "$target" >/dev/null 2>&1; }
# Print only one top-level property; service environments can contain private values.
service_field() {
  launchctl print "$target" 2>/dev/null |
    awk -v prefix="$(printf '\t')$1 = " 'index($0, prefix) == 1 { print substr($0, length(prefix) + 1); exit }'
}
listeners() { /usr/sbin/lsof -nP -t -iTCP:11435 -sTCP:LISTEN 2>/dev/null || :; }

if [[ -e "$plist" ]]; then
  [[ -f "$plist" ]] && cmp -s "$candidate" "$plist" || fail "Existing $plist differs from the Dossier configuration; leaving it in place."
elif loaded; then
  fail "Another loaded service already uses $label; leaving it in place."
fi

if loaded; then
  [[ "$(service_field path)" == "$plist" && "$(service_field program)" == "$binary" ]] ||
    fail "The loaded service has a different path or executable; leaving it in place."
else
  [[ -z "$(listeners)" ]] || fail "Port 11435 is already in use; leaving its listener in place."
  # Hard-link creation fails atomically if another process occupied this name.
  [[ -e "$plist" ]] || ln "$candidate" "$plist"
  [[ ! -L "$plist" && -f "$plist" ]] && cmp -s "$candidate" "$plist" || fail "The LaunchAgent changed during setup; leaving it in place."
  launchctl bootstrap "$domain" "$plist" || fail "Could not load $plist; check its status with launchctl print $target."
fi

ready=false
for ((attempt=0; attempt<30; attempt++)); do
  pid="$(service_field pid)"
  owner="$(listeners)"
  if [[ -n "$pid" && "$owner" == "$pid" ]] &&
     /usr/bin/curl --noproxy '*' -fsS --max-time 1 "http://$address/api/version" >/dev/null 2>&1; then
    ready=true
    break
  fi
  [[ -z "$owner" || -z "$pid" || "$owner" == "$pid" ]] || fail "Another process owns port 11435; no model operation was attempted."
  sleep 1
done
[[ "$ready" == true ]] || fail "The dedicated Ollama service did not become ready on $address."

# Set HOME only for the Ollama client process, so its key and state use the service directory.
client() { env HOME="$model_home" OLLAMA_HOST="$address" OLLAMA_NO_CLOUD=1 OLLAMA_MODELS="$models" "$binary" "$@"; }
if ! client show "$model" >/dev/null 2>&1; then
  installed="$(client list)" || fail "Could not list local models; skipping the download."
  if awk -v model="$model" '$1 == model { found=1 } END { exit !found }' <<<"$installed"; then
    fail "The local model is listed but cannot be opened; skipping the download."
  fi
  client pull "$model" || fail "Could not download $model."
  client show "$model" >/dev/null || fail "The downloaded model could not be opened."
fi
echo "Dossier model $model is ready on http://$address."
