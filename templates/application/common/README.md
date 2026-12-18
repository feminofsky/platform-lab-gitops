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

Open a PR for each change. The **verify** check covers the pinned runtime's tests, AMD64 and ARM64 builds, Trivy HIGH and CRITICAL findings, CycloneDX SBOMs and an AMD64 HTTP smoke test. Builds run on GitHub-hosted runners. The PR check creates its own temporary cluster.

After merge, [Delivery](.github/workflows/delivery.yml) publishes the scanned images to `ghcr.io/feminofsky/__APP__`. Cosign signs the index and attests each architecture's SBOM using GitHub OIDC. The job verifies the signature and attaches the rendered `gitops-__APP__` artifact. The digest is available in the job summary.

## Pull request previews

On a PR targeting main, the AMD64 image job loads the scanned archive into a new single-node kind cluster. A unique namespace carries the PR number, team and cost centre. The server has a read-only root filesystem, no service account token, no egress rule and a read-only synthetic token at `/var/run/preview/token`. A separate client can resolve DNS and reach port 8080. Never supply a production key, kubeconfig or real dataset to this job.

Read the Actions summary for the tested revision, internal Service URL, sampled CPU seconds, memory working set and reservation usage. To calculate a GBP estimate, set both repository variables `PREVIEW_VCPU_HOUR_GBP` and `PREVIEW_GIB_HOUR_GBP` to your agreed hourly rates. An unset pair is reported as unpriced. The estimate covers the app's CPU and memory requests over the sampled interval. It excludes runner, control plane, probe, network and storage costs.

The URL exists inside the disposable cluster only. The test checks readiness, liveness, service identity, revision and a loopback port forward. Cleanup runs on success and failure. Five-minute Pod deadlines and a 20-minute job timeout provide additional limits. Closing a PR requires no shared-cluster cleanup. Merging follows the normal signed delivery and GitOps path.

### Interactive review on a trusted checkout

With Docker, kubectl, kind 0.33.0, Helm 4, Trivy, Python 3.9+ and Git installed, check out and inspect the PR first. Run `make preview PR=42 MINUTES=15` from that checkout. The number labels your current source, it does not download a PR. This builds and scans locally and prints a temporary loopback URL. Use the Mac lab Docker context if applicable. The workload deadline is 1–60 minutes including startup. Press Ctrl-C to end the session early.

The preview uses its own temporary kubeconfig. After a hard interruption, use `kind get clusters` and match the exact random name printed at startup before removing a leftover preview. Never target the persistent lab cluster. This environment tests the HTTP contract and Cilium policies. Shared Argo CD, Kyverno, external data services and cloud IAM are outside this preview.

## Request deployment

1. Review [the proposed policy](deploy/signature.yaml) in the platform trust PR. Wait for Argo CD to sync it and for `verify-__APP__` to be ready. Only the exact `https://github.com/feminofsky/__APP__/.github/workflows/delivery.yml@refs/heads/main` identity is expected.
2. With [automated onboarding](https://github.com/feminofsky/platform-lab-gitops#onboard-a-new-application-with-automated-delivery), a separate job checks anonymous access to the signed digest and compares the rendered policy in platform main with the expected document. Only then can the main-only GitHub App job open a [catalog PR](https://github.com/feminofsky/platform-lab-gitops/pulls). A new GHCR package may require owner approval for public read access. Resolve any eligibility failure before rerunning failed jobs.
3. Without App setup, review the release artifact and propose its `kustomization.yaml` at `teams/__TEAM__/__NS__/__NAME__/kustomization.yaml` manually. Preserve custom overlay settings on subsequent releases.
4. After catalog review and merge, check that Argo CD discovers `__APP__`, syncs the deployment and completes the PostSync DNS hook. Revert the catalog change by PR to roll back. Never commit credentials or kubeconfigs.
