# Platform lab GitOps

Request an internal HTTP service with a namespace and a service name. Argo CD discovers the new folder after the PR merges. You don't need Kubernetes credentials, Terraform or an Argo CD account to propose a service.

## Find a research environment

Request a time-limited namespace through [Research environments](https://github.com/feminofsky/platform-lab/actions/workflows/environments.yml). Wait for platform review, merge, Argo CD sync and the five Kyverno baseline resources before submitting a workload. Both service forms accept the exact namespace name, for example `team-a-env-genomics`. A name alone gives no access. The catalog checks both team ownership and a unique in-cluster destination on the correct AppProject in platform main.

The three permanent team namespaces below remain available. GitHub Actions reads the approved manifests from platform main on every run. For local work with research environments, point to a current, trusted checkout of platform main. Without that setting the CLI knows only the permanent destinations and rejects unknown names.

```sh
export PLATFORM_LAB_ROOT=/absolute/path/to/platform-lab
python3 scripts/service.py namespaces
python3 scripts/service.py preview team-a-env-genomics results-api
```

The environment cost centre is applied to both the Deployment and DNS Job templates. At 00:00 UTC on the expiry date, the generators stop accepting new services and PR checks reject additions or edits under the expired path. Existing workloads keep running. Removal-only changes are allowed so a team can drain its environment. Renew or retire it through the platform workflow. Rerun checks before merging long-lived PRs because an earlier result does not refresh when a date or external grant changes.

## Choose a starting point

Use **Generate application** for a service you will develop. Use **Create a service** below for a static HTTP demo. Pick one route per namespace and service name.

### Generate an application repository

1. Open [Generate application](https://github.com/feminofsky/platform-lab-gitops/actions/workflows/application.yml) on `main`. Enter an approved namespace, service name and runtime (`go`, `python` or `node`). For example, use `team-a-research`, `results-api` and `go`.
2. Wait for both image scans and the AMD64 tests. Download the **source-go** artifact for this example, unzip it and extract the tarball. Run `make test` and `make run` inside the extracted folder. Check `http://localhost:8080/readyz`.
3. The form is preview-only. You get the source, Dockerfile, delivery workflow and two CycloneDX SBOMs. No branch, repository, image release or deployment is created. Artifacts expire after seven days.

With the [local prerequisites](#work-locally), generate the same starter without GitHub Actions.

```sh
python3 scripts/application.py team-a-research results-api go
cd generated/team-a-research-results-api
make test
```

### Ephemeral PR environments

Newly generated services run a disposable Kubernetes preview in the AMD64 PR job. A successful preview is part of `verify`. The job uses the scanned PR image, a synthetic secret, a ClusterIP endpoint and Cilium isolation. No shared cluster access or image publication is needed. The endpoint lasts for the checks. For an interactive session, use `make preview PR=42 MINUTES=15` in a trusted checkout of the generated application.

The catalog tests the same scripts on template PRs for all three runtimes, including an actual Kubernetes deadline check for Go. Manual generator runs stay source-only. See the [generated service guide](templates/application/common/README.md#pull-request-previews) for cost rates, cleanup and local prerequisites. Existing repositories need a reviewed template update to opt in.

### Onboard a new application with automated delivery

The Actions form stays read-only. Preview the generated source first, including `deploy/signature.yaml`. Use one of the following owner workflows from a reviewed checkout of catalog main. They create new **public** repositories and cannot adopt an existing one.

| Option | Outcome |
| --- | --- |
| No flag | Local source archive, proposed trust policy and temporary overlay validation |
| `--create-public` | Protected application repository and bootstrap PR, with manual deployment proposals |
| `--onboard-public` | Same bootstrap plus a separate platform trust PR and automatic release PRs |

**Owner setup** requires Git, OpenSSL, the local prerequisites below and GitHub CLI authenticated as `feminofsky` with public repository creation, administration, workflow, environment and PR access. Protect catalog main with required PRs, the `catalog` check and admin enforcement. Setup will stop if these protections are missing.

Create a dedicated private GitHub App for this service. Disable webhooks, grant only Contents and Pull requests read/write plus mandatory metadata access, and install it **only** on `feminofsky/platform-lab-gitops`. Verify the installation and client ID before running the command. Use a dedicated key outside Git with mode 600. Never paste a key into a request, log or command argument. Application main maintainers can change the workflow, so grant write access only to trusted maintainers. The App has catalog-wide branch write access, not folder-level isolation.

Example for a new service, after approval to create its public repository and configure its GitHub environment. Set `APP_CLIENT_ID` to the client ID, and `APP_KEY_PATH` to the absolute PEM filename on the owner workstation. Use a fresh output directory.

```sh
python3 scripts/application.py team-a-research results-api go \
  --out generated/onboard-results --onboard-public \
  --client-id "$APP_CLIENT_ID" --app-key "$APP_KEY_PATH"
```

The owner command checks catalog main and renders the proposed policy against platform main before creating anything remotely. It sets the new repository's required `verify` check and PR rule for admins too. The lab allows owner self-merge with zero required approvals. It verifies the `gitops` environment permits only the branch `main`, sends the key via stdin to GitHub CLI and enables proposals last. It does not change the catalog or merge any PR.

**Review in this order**

1. **Platform trust PR** in `platform-lab`. Review the two-file change under `policies/kyverno`. The policy binds this GHCR repository to the exact main workflow identity. Wait for platform CI, merge after review and confirm the Argo CD `kyverno-policies` application is synced and the ImageValidatingPolicy is ready.
2. **Bootstrap PR** in the new application repository. Review CODEOWNERS and the delivery workflow, then merge when `verify` passes. This publishes the signed GHCR index and attests both architecture SBOMs. Automatic proposals require anonymous read access. If the new package is private, leave it private unless public access is approved. After enabling public access, rerun the failed jobs. The eligibility job checks the digest can be read and the rendered policy in platform main matches exactly before the App token job can run. It cannot verify live cluster readiness.
3. **Release PR** in this catalog. Review the single digest-pinned overlay, source commit, signing evidence and `catalog` result. Merging triggers Argo CD sync. Check rollout, readiness and the DNS hook. Revert the catalog change through a PR to roll back. Remove trust only after the workload has been retired.

**Recovery**. There is no automatic deletion or rollback of remote resources. If setup stops, inspect the new repository, its protections, environment and open PRs before completing missing steps manually. Never rerun creation to overwrite an existing repository. If an App key must be replaced, revoke it at the App and update the environment secret. For a failed eligibility check, fix the package visibility or restore the reviewed policy, then rerun failed jobs. For a custom overlay, use the release artifact to update the digest by hand. Closed deployment PRs stay closed on retries.

### Create a static service in GitHub

1. Open [Create a service](https://github.com/feminofsky/platform-lab-gitops/actions/workflows/onboard.yml) in **Actions**. Choose **Run workflow** on `main`. You need write access to this repository.
2. Enter an approved namespace and a name such as `results-api`. Use **Preview without creating a branch** to see the generated file and addresses first.
3. For a real proposal, leave preview unchecked. The run summary links to a comparison with `main`. Review the single new file and click **Create pull request**. The workflow creates a review branch only.
4. Wait for the **catalog** check and review the application and namespace in its summary. Merge through a PR. Argo CD then creates the Application, syncs the workload and runs a PostSync DNS lookup.

The platform team maintains the [ApplicationSets](https://github.com/feminofsky/platform-lab/blob/main/gitops/apps/catalog-sets.yaml) and [AppProjects](https://github.com/feminofsky/platform-lab/blob/main/gitops/apps/catalog-projects.yaml). The workflow derives the owner from the namespace. The choices reflect deployment destinations. They do not enforce per-user access within this repository.

| Owner | Namespace | Existing examples |
| --- | --- | --- |
| Team A | team-a | api, web, payments |
| Team A | team-a-research | notebooks |
| Team B | team-b | portal |
| Platform | platform-tools | status (platform-managed, excluded from the form) |

### Example for a research team

Choosing `team-a-research` and `results-api` gives the following proposed resources.

| Item | Value |
| --- | --- |
| Argo CD application | `team-a-research-results-api` |
| AppProject | `team-a-services` |
| File | `teams/team-a/team-a-research/results-api/kustomization.yaml` |
| Deployment and internal Service | `results-api-http` |
| In-cluster DNS | `results-api-http.team-a-research.svc.cluster.local` |
| PostSync Job | `results-api-check` |

The [shared HTTP starter](bases/http) serves a static page from a ConfigMap using a digest-pinned BusyBox image. It includes resource requests and limits, ownership labels, a non-root container, read-only root filesystem, readiness probe and an internal ClusterIP Service. Default-deny networking still applies. The DNS hook checks discovery only. Connecting a custom application image and authorizing service traffic require separate reviewed changes.

## Work locally

Use Python 3.9+, kubectl with Kustomize and PyYAML. Run from the repository root, preferably inside a Python virtual environment.

```sh
python3 -m pip install --only-binary=:all: PyYAML==6.0.3
python3 scripts/service.py list
python3 scripts/service.py preview team-a-research results-api
```

The list reflects the checkout. A preview renders and validates the full candidate catalog in a temporary directory. Neither command reads the cluster.

To propose the example from a clean checkout of main, use the following commands with GitHub CLI.

```sh
git switch -c onboard/research-results
python3 scripts/service.py new team-a-research results-api
git add -- teams/team-a/team-a-research/results-api/kustomization.yaml
git diff --cached
git commit -m "Add Team A research results service"
git push -u origin HEAD
gh pr create --base main --fill
```

Run the same checks as CI with `python3 scripts/check.py` and `python3 -m unittest discover -s tests -v`. They render manifests locally without building a cluster.

## Deployment and troubleshooting

- Use lowercase letters, digits and hyphens. Start with a letter and end with a letter or digit. The full `<namespace>-<service>` name must be unique and at most 53 characters. One service name can be used in several namespaces.
- An existing service is never overwritten. For a change, open a PR against its existing overlay. The [payments pipeline](https://github.com/feminofsky/payments-service) proposes a signed GHCR index by digest. The Team A API uses a signed local lab image.
- If discovery stalls, check the merged path, ApplicationSet owner, sync revision and PostSync Job. A successful application shows **Synced**, **Healthy** and **Succeeded**. With local lab access, inspect `kubectl -n argocd get application team-a-research-results-api` and `kubectl -n team-a-research rollout status deployment/results-api-http`.
- To remove a service, review a PR deleting its folder. Argo CD prunes that Application and its managed objects. Renaming a folder also removes the old Application.
- Request additional research destinations through the platform workflow. A new team still requires a platform review, a fixed-project ApplicationSet and corresponding ownership and grant checks.
- Keep registry credentials, signing keys and cluster access out of Git. The onboarding workflow needs no GitHub App private key. The cross-repository payments release automation has its own separate setup.
