#!/usr/bin/env bash
set -euo pipefail
image=ghcr.io/feminofsky/__APP__
cosign=$RUNNER_TEMP/cosign
curl -fsSL --retry 3 https://github.com/sigstore/cosign/releases/download/v3.1.6/cosign-linux-amd64 -o "$cosign"
echo "318a99ade4156a0c4113aa983b46c0a0830fa7896a096c63121ee47b610a94c6  $cosign" | sha256sum -c -
chmod +x "$cosign"
echo "$GH_TOKEN" | docker login ghcr.io -u "$GITHUB_ACTOR" --password-stdin
unset GH_TOKEN
trap 'docker logout ghcr.io' EXIT
refs=()
for arch in amd64 arm64; do
  # Publish the archives that passed Trivy without rebuilding either image.
  docker load -i "image-$arch/image.tar"
  [[ $(docker image inspect "service:$arch" -f '{{.Architecture}}') == "$arch" ]]
  tag="$image:$GITHUB_SHA-$arch"
  docker tag "service:$arch" "$tag"
  docker push "$tag" | tee "$RUNNER_TEMP/push.log"
  digest=$(awk '{for(i=1;i<=NF;i++) if($i=="digest:") print $(i+1)}' "$RUNNER_TEMP/push.log")
  [[ "$digest" =~ ^sha256:[a-f0-9]{64}$ ]]
  refs+=("$image@$digest")
  "$cosign" attest --yes --type cyclonedx --predicate "image-$arch/sbom.cdx.json" "$image@$digest"
done

docker buildx imagetools create --tag "$image:$GITHUB_SHA" --metadata-file "$RUNNER_TEMP/index.json" "${refs[@]}"
digest=$(jq -er '."containerimage.descriptor".digest // ."containerimage.digest"' "$RUNNER_TEMP/index.json")
[[ "$digest" =~ ^sha256:[a-f0-9]{64}$ ]]
ref="$image@$digest"
docker buildx imagetools inspect --raw "$ref" > "$RUNNER_TEMP/manifest.json"
for child in "${refs[@]}"; do
  jq -e --arg digest "${child##*@}" 'any(.manifests[]; .digest == $digest)' "$RUNNER_TEMP/manifest.json"
done
"$cosign" sign --yes "$ref"
"$cosign" verify --certificate-identity "https://github.com/$GITHUB_WORKFLOW_REF" \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com "$ref"
echo "digest=$digest" >> "$GITHUB_OUTPUT"
printf 'Verified multi-architecture image\n\n`%s`\n' "$ref" >> "$GITHUB_STEP_SUMMARY"
