#!/usr/bin/env bash
# This step has no cloud, package write, signing, or cluster credentials.
set -euo pipefail
[[ "$GITHUB_EVENT_NAME" == pull_request && "$PR_NUMBER" =~ ^[1-9][0-9]*$ ]]
tools=$(mktemp -d "$RUNNER_TEMP/preview-tools.XXXXXXXX")
trap 'rm -rf "$tools"' EXIT
curl --retry 3 -fsSL https://github.com/kubernetes-sigs/kind/releases/download/v0.33.0/kind-linux-amd64 -o "$tools/kind"
echo "aee6151561422756b764a4ae28e7f44cda5af5a9eead3cc9985112b1de8d8e0d  $tools/kind" | sha256sum -c -
chmod +x "$tools/kind"
curl --retry 3 -fsSL https://get.helm.sh/helm-v4.3.3-linux-amd64.tar.gz -o "$tools/helm.tgz"
echo "6cdf79e68da335e67f615c89c9ff090ff4733dbfef5ee8fd5f93ffbdd7460656  $tools/helm.tgz" | sha256sum -c -
tar -xzf "$tools/helm.tgz" -C "$tools" linux-amd64/helm
export PATH="$tools:$tools/linux-amd64:$PATH"
python3 -u scripts/preview.py --ci "$@"
