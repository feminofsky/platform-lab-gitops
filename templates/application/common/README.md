# __APP__

__TEAM__ owns this __LANG__ HTTP service. The intended namespace is `__NS__`.
Run `make test` and `make run` with __RUNTIME__ installed. The lab starter uses the standard library.

```sh
curl -fsS http://localhost:8080/
curl -fsS http://localhost:8080/healthz
curl -fsS http://localhost:8080/readyz
```

The Python runtime omits SQLite and pip. The Node.js runtime omits npm and Yarn. Add dependencies at build time and review the resulting scans if you extend the starter.

The root endpoint reports the service name and build revision. Customize readiness to reflect your dependencies before routing real traffic.

## Delivery

Open a PR for each change. The **verify** check covers the pinned runtime's tests, AMD64 and ARM64 builds, Trivy HIGH and CRITICAL findings, CycloneDX SBOMs and an AMD64 HTTP smoke test. Builds run with GitHub-hosted Docker. No cluster is required.

After merge, [Delivery](.github/workflows/delivery.yml) publishes the scanned images to `ghcr.io/feminofsky/__APP__`. Cosign signs the index and attests each architecture's SBOM using GitHub OIDC. The job verifies the signature and attaches the rendered `gitops-__APP__` artifact. The digest is available in the job summary.

## Request deployment

1. Confirm the workload can pull the image. Ask the platform owner to configure Kyverno for the GitHub Actions issuer and `https://github.com/feminofsky/__APP__/.github/workflows/delivery.yml@refs/heads/main`. The lab payments policy covers only payments-service.
2. Place the artifact's `kustomization.yaml` at `teams/__TEAM__/__NS__/__NAME__/kustomization.yaml` in [the catalog](https://github.com/feminofsky/platform-lab-gitops). Open a review PR. For subsequent releases preserve any local customization and update only the digest.
3. Once approved and merged, Argo CD discovers `__APP__`. Check sync, health and the PostSync DNS hook. Network access is subject to the namespace policies. Revert the catalog commit through a PR to roll back.

For automatic proposals, configure a dedicated GitHub App installed only on the catalog with Contents and Pull requests write permissions. Restrict the `gitops` environment to the main branch and set its secret `GITOPS_PRIVATE_KEY`. Set the repository variable `GITOPS_CLIENT_ID` last. The job skips proposals until configured, never merges, and stops if replacing a custom overlay would discard edits. Never commit a key or kubeconfig.
