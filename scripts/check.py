"""Render the directories Argo discovers and check the platform contract."""
from pathlib import Path
import os
import re
import subprocess
import yaml

from catalog import discover, ENVIRONMENTS, expired


def validate(root, entry, resources):
    folder, team, namespace = entry.folder, entry.team, entry.namespace
    service, app = entry.name, entry.app

    def require(ok, message):
        if not ok:
            raise ValueError(f'{folder}: {message}')

    manifests = subprocess.check_output(['kubectl', 'kustomize', str(folder)], cwd=root, text=True)
    objects = list(yaml.safe_load_all(manifests))
    kinds = {obj['kind'] for obj in objects}
    require(len(objects) == 4 and kinds == {'Service', 'Deployment', 'ConfigMap', 'Job'},
            f'expected exactly one Service, Deployment, ConfigMap and Job, got {len(objects)} objects {kinds}')
    for obj in objects:
        kind, meta = obj['kind'], obj['metadata']
        key = (namespace, kind, meta['name'])
        require('namespace' not in meta and key not in resources, f'override or collision {key}')
        require(meta['name'].startswith(service + '-'), 'service prefix must match directory')
        resources.add(key)
        if kind == 'Service':
            require(meta['name'] == service + '-http', 'DNS hook expects <service>-http')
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
        if namespace in ENVIRONMENTS:
            require(labels['cost-centre'] == ENVIRONMENTS[namespace][1], 'wrong environment cost centre')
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


def check(root):
    apps = discover(root)
    resources = set()
    for entry in apps.values():
        validate(root, entry, resources)
    return apps


def check_expired_changes(paths):
    # Deletions are excluded by the caller so an expired environment can drain.
    for path in paths:
        parts = Path(path).parts
        if len(parts) >= 4 and parts[0] == 'teams' and expired(parts[2]):
            raise ValueError(f'{parts[2]} has expired. Only removals are allowed until renewal.')


if __name__ == '__main__':
    try:
        apps = check(Path(__file__).resolve().parents[1])
        if os.getenv('GITHUB_EVENT_NAME') == 'pull_request':
            check_expired_changes(subprocess.check_output(
                ['git', 'diff', '--name-only', '--no-renames', '--diff-filter=d', '-z', 'HEAD^1', 'HEAD'],
                text=True).split('\0'))
    except (ValueError, subprocess.CalledProcessError) as error:
        raise SystemExit(str(error))
    for entry in apps.values():
        print(f'{entry.app} -> {entry.namespace} (4 resources)')
    print('Validated', len(apps), 'Applications')
    if os.getenv('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a') as summary:
            print(f'## {len(apps)} validated applications\n', file=summary)
            print('| Argo CD application | Namespace | Internal DNS after sync |', file=summary)
            print('| --- | --- | --- |', file=summary)
            for entry in apps.values():
                print(f'| `{entry.app}` | `{entry.namespace}` | `{entry.dns}` |', file=summary)
