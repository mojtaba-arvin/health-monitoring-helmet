#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(git -C "$SCRIPT_DIR/../.." rev-parse --show-toplevel)"
: "${SOPS_AGE_KEY_FILE:?Set SOPS_AGE_KEY_FILE to an external age identity file}"
: "${1:?Usage: decrypt-secrets.sh encrypted-file.enc.yaml absolute-output-directory}"
: "${2:?Usage: decrypt-secrets.sh encrypted-file.enc.yaml absolute-output-directory}"

command -v sops >/dev/null 2>&1 || {
  echo "sops is required to decrypt the encrypted configuration." >&2
  exit 127
}
[[ -r "$SOPS_AGE_KEY_FILE" ]] || {
  echo "SOPS_AGE_KEY_FILE is not readable." >&2
  exit 1
}

KEY_PATH="$(realpath "$SOPS_AGE_KEY_FILE")"
case "$KEY_PATH" in
  "$REPO_ROOT"/*)
    echo "Refusing to read private key material from inside the repository." >&2
    exit 1
    ;;
esac

ENCRYPTED_FILE="$(realpath "$1")"
[[ -f "$ENCRYPTED_FILE" ]] || {
  echo "Encrypted input file does not exist." >&2
  exit 1
}
FILE_NAME="$(basename "$ENCRYPTED_FILE")"
[[ "$FILE_NAME" == *.enc.yaml ]] || {
  echo "Input must use the .enc.yaml suffix." >&2
  exit 1
}
OUTPUT_NAME="${FILE_NAME%.enc.yaml}.yaml"

OUTPUT_DIR="$(realpath -m "$2")"
case "$OUTPUT_DIR/" in
  "$REPO_ROOT/"*)
    echo "Refusing to write decrypted secrets inside the repository." >&2
    exit 1
    ;;
esac
mkdir -p "$OUTPUT_DIR"
OUTPUT_FILE="$OUTPUT_DIR/$OUTPUT_NAME"
[[ ! -e "$OUTPUT_FILE" ]] || {
  echo "Refusing to overwrite an existing plaintext secret file." >&2
  exit 1
}

umask 077
TEMP_FILE="$(mktemp "$OUTPUT_DIR/.secrets.XXXXXX")"
cleanup() { rm -f "$TEMP_FILE"; }
trap cleanup EXIT

SOPS_AGE_KEY_FILE="$KEY_PATH" sops --decrypt "$ENCRYPTED_FILE" > "$TEMP_FILE"
chmod 600 "$TEMP_FILE"
mv -- "$TEMP_FILE" "$OUTPUT_FILE"
trap - EXIT
printf 'Decrypted configuration written with mode 0600 to %s\n' "$OUTPUT_FILE"
