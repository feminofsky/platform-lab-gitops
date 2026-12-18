# __APP__

__TEAM__ owns this __LANG__ HTTP service. The intended namespace is `__NS__`.
Run `make test` and `make run` with __RUNTIME__ installed. The lab starter uses the standard library.

```sh
curl -fsS http://localhost:8080/
curl -fsS http://localhost:8080/healthz
curl -fsS http://localhost:8080/readyz
```

The Python and Node.js runtimes omit BusyBox and its shell. Use direct executable commands for probes and entrypoints. Python also omits SQLite and pip. Node.js omits npm and Yarn. Add dependencies at build time and review the resulting scans if you extend the starter.

The root endpoint reports the service name and build revision. Customize readiness to reflect your dependencies before routing real traffic.

## Delivery

Open a PR for each change. The **verify** check covers the pinned runtime's tests, AMD64 and ARM64 builds, Trivy HIGH and CRITICAL findings, CycloneDX SBOMs and an AMD64 HTTP smoke test. Builds run with GitHub-hosted Docker. No cluster is required.

After merge, [Delivery](.github/workflows/delivery.yml) publishes the scanned images to `ghcr.io/feminofsky/__APP__`. Cosign signs the index and attests each architecture's SBOM using GitHub OIDC. The job verifies the signature and attaches the rendered `gitops-__APP__` artifact. The digest is available in the job summary.

## Request deployment

1. Review [the proposed policy](deploy/signature.yaml) in the platform trust PR. Wait for Argo CD to sync it and for `verify-__APP__` to be ready. Only the exact `https://github.com/feminofsky/__APP__/.github/workflows/delivery.yml@refs/heads/main` identity is expected.
2. With [automated onboarding](https://github.com/feminofsky/platform-lab-gitops#onboard-a-new-application-with-automated-delivery), a separate job checks anonymous access to the signed digest and compares the rendered policy in platform main with the expected document. Only then can the main-only GitHub App job open a [catalog PR](https://github.com/feminofsky/platform-lab-gitops/pulls). A new GHCR package may require owner approval for public read access. Resolve any eligibility failure before rerunning failed jobs.
3. Without App setup, review the release artifact and propose its `kustomization.yaml` at `teams/__TEAM__/__NS__/__NAME__/kustomization.yaml` manually. Preserve custom overlay settings on subsequent releases.
4. After catalog review and merge, check that Argo CD discovers `__APP__`, syncs the deployment and completes the PostSync DNS hook. Revert the catalog change by PR to roll back. Never commit credentials or kubeconfigs.
