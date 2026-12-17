#!/usr/bin/env bash
set -euo pipefail
if [[ $# != 1 || ! $1 =~ ^sha256:[0-9a-f]{64}$ ]]; then
  echo 'Expected one immutable sha256 digest' >&2
  exit 2
fi
sed "s/__DIGEST__/$1/g" "$(dirname "$0")/../deploy/kustomization.yaml.tmpl"
