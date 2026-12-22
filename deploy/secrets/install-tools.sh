#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=tool-versions.env
source "$SCRIPT_DIR/tool-versions.env"

command -v go >/dev/null 2>&1 || {
  echo "Go is required to install the pinned SOPS/age test tools." >&2
  exit 127
}

GOBIN="${GOBIN:-$(go env GOPATH)/bin}"
mkdir -p "$GOBIN"
GOBIN="$GOBIN" go install "github.com/getsops/sops/v3/cmd/sops@${SOPS_VERSION}"
GOBIN="$GOBIN" go install "filippo.io/age/cmd/age-keygen@${AGE_VERSION}"

printf 'Installed sops %s and age-keygen %s into %s\n' "$SOPS_VERSION" "$AGE_VERSION" "$GOBIN"
