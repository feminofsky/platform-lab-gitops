# Platform lab GitOps

Argo CD watches this repository's `main` branch. The [platform root](https://github.com/feminofsky/platform-lab/tree/main/gitops/apps)
owns namespaces, AppProjects and ApplicationSets. Service folders contain workload resources only.
Each discovered directory becomes an independently synced Application with pruning and self-healing.

| Owner | Namespace | Example services |
| --- | --- | --- |
| Team A | team-a | api, web |
| Team A | team-a-research | notebooks |
| Team B | team-b | portal |
| Platform | platform-tools | status |

These are small HTTP demo workloads. Default-deny still applies. A successful sync grants no extra network access.

## Add a service

1. Copy `teams/team-a/team-a/web` to a sibling directory such as `teams/team-a/team-a/search`.
2. Change `namePrefix` to `search-`, the service label to `search` and the page text. For a different team also change the team label. Keep the destination namespace out of the YAML.
3. Open a PR. The `catalog` check runs Kustomize and validates project destinations, selectors, names, image references and resource budgets without a cluster.
4. Merge after checks pass. The directory generator discovers the new path and creates `team-a-search`. Watch the Deployment and PostSync Job in Argo CD. No per-service registration or local deployment command is needed.

Team folders follow `teams/<team>/<namespace>/<service>`. Platform services use `platform/<service>`.
A new namespace requires a platform PR first. Add the labelled namespace and grant the owning AppProject that exact destination. Update the matching allowlist in `scripts/check.py` here. A new team also needs its own fixed-project ApplicationSet.
Removing a service folder prunes its Application and managed resources. Review renames as deletions.

## Checks at sync time

The shared HTTP base runs unprivileged, has a readiness probe and uses a PostSync Job to resolve its own Service via DNS.
The local Team A API overlay uses the lab's signed registry image. Kyverno verifies and pins it at Pod admission.
Other demos use digest-pinned BusyBox. The lab registry override is for kind only.
The bootstrap builds and signs outside the cluster. No signing key or Kubernetes credentials are required in this repo.
Quota, deliberate policy violations and the Hubble isolation probe stay in disposable platform CI.

Run `python3 scripts/check.py` locally with kubectl and PyYAML installed.
