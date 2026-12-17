# Platform lab GitOps

Request an internal HTTP service with a namespace and a service name. Argo CD discovers the new folder after the PR merges. You don't need Kubernetes credentials, Terraform or an Argo CD account to propose a service.

## Choose a starting point

Use **Generate application** for a service you will develop. Use **Create a service** below for a static HTTP demo. Pick one route per namespace and service name.

### Generate an application repository

1. Open [Generate application](https://github.com/feminofsky/platform-lab-gitops/actions/workflows/application.yml) on `main`. Choose a namespace, service name and runtime (`go`, `python` or `node`). For example, use `team-a-research`, `results-api` and `go`.
2. Wait for both image scans and the AMD64 tests. Download the **source-go** artifact for this example, unzip it and extract the tarball. Run `make test` and `make run` inside the extracted folder. Check `http://localhost:8080/readyz`.
3. The form is preview-only. You get the source, Dockerfile, delivery workflow and two CycloneDX SBOMs. No branch, repository, image release or deployment is created. Artifacts expire after seven days.

With the [local prerequisites](#work-locally), generate the same starter without GitHub Actions.

```sh
python3 scripts/application.py team-a-research results-api go
cd generated/team-a-research-results-api
make test
```

**Publishing is optional.** From a reviewed checkout of catalog main, the owner can rerun the generator with a fresh output directory and `--create-public`. This creates a new public `feminofsky/<namespace>-<service>` repository, protects main with a PR and the **verify** check, and opens a bootstrap PR. It requires Git and GitHub CLI authenticated as the owner with repository administration and workflow write access. It uses fresh templates, so add your custom changes to the bootstrap branch. A failed setup can leave the new repository in place. Inspect it before retrying.

Merging that bootstrap PR publishes a signed GHCR image. Before deployment, arrange pull access and a Kyverno rule for the new workflow identity. The payments rule only covers payments-service. The release provides a digest-pinned manifest for a catalog PR. Optional GitHub App automation is documented in the [generated README](templates/application/common/README.md). Argo CD sees the service only after the catalog PR merges.

### Create a static service in GitHub

1. Open [Create a service](https://github.com/feminofsky/platform-lab-gitops/actions/workflows/onboard.yml) in **Actions**. Choose **Run workflow** on `main`. You need write access to this repository.
2. Pick a namespace and enter a name such as `results-api`. Use **Preview without creating a branch** to see the generated file and addresses first.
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
- A new namespace needs a platform PR for the namespace and AppProject grant, followed by an update to `OWNERS` in [catalog.py](scripts/catalog.py) and the form choices in [onboarding](.github/workflows/onboard.yml) and [generation](.github/workflows/application.yml). New teams also need a fixed-project ApplicationSet.
- Keep registry credentials, signing keys and cluster access out of Git. The onboarding workflow needs no GitHub App private key. The cross-repository payments release automation has its own separate setup.
