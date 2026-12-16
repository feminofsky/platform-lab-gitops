"""Render the directories Argo discovers and check the platform contract."""
from pathlib import Path
import re
import subprocess
import yaml

# Mirrors the destinations explicitly granted by platform-lab AppProjects.
allowed = {'team-a': {'team-a', 'team-a-research'}, 'team-b': {'team-b'},
           'platform': {'platform-tools'}}
names = set()
resources = set()


def require(ok, message):
    if not ok:
        raise SystemExit(f'{folder}: {message}')


def validate(folder, team, namespace):
    service = folder.name
    app = f'{namespace}-{service}'
    require(namespace in allowed.get(team, ()), f'{team} cannot target {namespace}')
    require(re.fullmatch('[a-z][a-z0-9-]*[a-z0-9]|[a-z]', service) and len(app) <= 53, 'invalid app name')
    require(app not in names, f'collision on {app}')
    names.add(app)
    require((folder / 'kustomization.yaml').is_file(), 'missing Kustomization')
    manifests = subprocess.check_output(['kubectl', 'kustomize', str(folder)], text=True)
    objects = list(yaml.safe_load_all(manifests))
    kinds = {obj['kind'] for obj in objects}
    require(kinds == {'Service', 'Deployment', 'ConfigMap', 'Job'}, f'unexpected resource set {kinds}')
    for obj in objects:
        kind, meta = obj['kind'], obj['metadata']
        key = (namespace, kind, meta['name'])
        require('namespace' not in meta and key not in resources, f'override or collision {key}')
        require(meta['name'].startswith(service + '-'), 'service prefix must match directory')
        resources.add(key)
        if kind == 'Service':
            require(obj['spec'].get('type') == 'ClusterIP', 'internal Services only')
            require(obj['spec']['selector'] == {'component': 'server', 'team': team, 'service': service},
                    'selector must isolate this service')
        if kind not in ('Job', 'Deployment'):
            continue
        if kind == 'Job':
            require(meta['annotations']['argocd.argoproj.io/hook'] == 'PostSync', 'expected a PostSync Job')
        template = obj['spec']['template']
        labels = template['metadata']['labels']
        require(labels['team'] == team and labels['service'] == service and labels['cost-centre'], 'wrong labels')
        spec = template['spec']
        require(spec['automountServiceAccountToken'] is False, 'no service account tokens')
        for c in spec['containers'] + spec.get('initContainers', []):
            image = c['image']
            if app == 'team-a-api':
                require(image == 'localhost:5001/platform-lab/registry-smoke:1.0.0', 'expected signed lab image')
            else:
                require(re.fullmatch(r'.+@sha256:[a-f0-9]{64}', image), f'unpinned image {image}')
            require(not c.get('securityContext', {}).get('privileged'), 'privileged container')
            for budget in ['requests', 'limits']:
                require({'cpu','memory'} <= c['resources'][budget].keys(), 'missing resource budget')
    print(f'{app} -> {namespace} ({len(objects)} resources)')


for root, depth in [('teams', 4), ('platform', 2)]:
    for folder in sorted(Path(root).rglob('*')):
        if folder.is_symlink():
            raise SystemExit(f'No symlinks in the catalog: {folder}')
        if not folder.is_dir():
            if folder.name == 'kustomization.yaml':
                require(len(folder.parent.parts) == depth, 'wrong service folder depth')
            continue
        if len(folder.parts) == depth:
            if root == 'teams':
                validate(folder, *folder.parts[1:3])
            else:
                validate(folder, 'platform', 'platform-tools')
if not names:
    raise SystemExit('No services discovered')
print('Validated', len(names), 'Applications')
