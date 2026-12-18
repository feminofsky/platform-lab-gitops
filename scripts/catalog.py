"""Paths and names shared by service onboarding and catalog validation."""
from dataclasses import dataclass
from datetime import date, datetime, timezone
import os
from pathlib import Path
import re

import yaml

PERMANENT = {'team-a': 'team-a', 'team-a-research': 'team-a', 'team-b': 'team-b'}


def inventory(root):
    """Read data only. An environment needs both a platform namespace and its exact team grant."""
    apps = Path(root) / 'gitops/apps'
    grants = {}
    for project in yaml.safe_load_all((apps / 'catalog-projects.yaml').read_text()):
        if project['kind'] != 'AppProject':
            raise ValueError('Unexpected project document')
        for dest in project['spec']['destinations']:
            name = dest['namespace']
            if name in grants or dest != {'namespace': name, 'server': 'https://kubernetes.default.svc'}:
                raise ValueError(f'Duplicate or unsafe destination {name}')
            grants[name] = project['metadata']['name']
    seen, environments = set(), {}
    for obj in yaml.safe_load_all((apps / 'team-namespaces.yaml').read_text()):
        meta = obj['metadata']
        name, labels = meta['name'], meta['labels']
        if obj['kind'] != 'Namespace' or name in seen:
            raise ValueError(f'Invalid namespace {name}')
        seen.add(name)
        team = 'platform' if name == 'platform-tools' else 'team-' + labels['platform/team']
        if grants.get(name) != team + '-services':
            raise ValueError(f'Missing or mismatched grant for {name}')
        if name == 'platform-tools':
            continue
        if name in PERMANENT:
            if team != PERMANENT[name]:
                raise ValueError(f'Wrong owner for {name}')
            continue
        cost = labels['cost-centre']
        slug = name.removeprefix(team + '-env-')
        if (team not in ('team-a', 'team-b') or labels.get('team') != team or slug == name or
                labels.get('platform-lab.dev/managed') != 'self-service' or
                not all(isinstance(v, str) and re.fullmatch('[a-z]([a-z0-9-]{0,22}[a-z0-9])?', v)
                        for v in (slug, cost))):
            raise ValueError(f'Invalid platform environment {name}')
        expires = date.fromisoformat(meta['annotations']['platform-lab.dev/expires-on'])
        environments[name] = (team, cost, expires)
    if seen != set(grants) or not set(PERMANENT) <= seen:
        raise ValueError('Incomplete platform namespace inventory')
    return environments


def expired(namespace):
    return namespace in ENVIRONMENTS and datetime.now(timezone.utc).date() >= ENVIRONMENTS[namespace][2]


ENVIRONMENTS = inventory(os.environ['PLATFORM_LAB_ROOT']) if 'PLATFORM_LAB_ROOT' in os.environ else {}
OWNERS = {**PERMANENT, **{ns: info[0] for ns, info in ENVIRONMENTS.items()}}


@dataclass(frozen=True)
class Service:
    namespace: str
    name: str

    def __post_init__(self):
        if self.namespace not in OWNERS and self.namespace != 'platform-tools':
            raise ValueError(f'Unknown namespace {self.namespace!r}')
        if not re.fullmatch('[a-z]([a-z0-9-]*[a-z0-9])?', self.name):
            raise ValueError('Use a lowercase service name starting with a letter, ending with '
                             'a letter or digit, and containing only letters, digits and hyphens.')
        if len(self.app) > 53:
            raise ValueError(f'Service name too long for {self.namespace}. '
                             f'Use at most {52 - len(self.namespace)} characters.')

    @property
    def team(self):
        return 'platform' if self.namespace == 'platform-tools' else OWNERS[self.namespace]

    @property
    def cost_labels(self):
        if self.namespace not in ENVIRONMENTS:
            return ''
        cost = ENVIRONMENTS[self.namespace][1]
        return f'  - pairs:\n      cost-centre: "{cost}"\n    includeTemplates: true\n'

    @property
    def app(self):
        return f'{self.namespace}-{self.name}'

    @property
    def folder(self):
        if self.team == 'platform':
            return Path('platform', self.name)
        return Path('teams', self.team, self.namespace, self.name)

    @property
    def dns(self):
        return f'{self.name}-http.{self.namespace}.svc.cluster.local'


def discover(root):
    """Mirror the ApplicationSet generators and reject ambiguous app names."""
    apps = {}
    for directory, depth in [('teams', 4), ('platform', 2)]:
        start = root / directory
        if start.is_symlink() or not start.is_dir():
            raise ValueError(f'Expected a real directory at {directory}')
        for path in sorted(start.rglob('*')):
            folder = path.relative_to(root)
            if path.is_symlink():
                raise ValueError(f'No symlinks in the catalog: {folder}')
            if not path.is_dir():
                if path.name == 'kustomization.yaml' and len(folder.parent.parts) != depth:
                    raise ValueError(f'{folder}: wrong service folder depth')
                continue
            if len(folder.parts) != depth:
                continue
            namespace = folder.parent.name if directory == 'teams' else 'platform-tools'
            entry = Service(namespace, folder.name)
            if folder != entry.folder:
                raise ValueError(f'{folder}: {namespace} belongs under {entry.folder.parent}')
            if entry.app in apps:
                raise ValueError(f'Application {entry.app} collides with {apps[entry.app].folder}')
            if not (path / 'kustomization.yaml').is_file():
                raise ValueError(f'{folder}: missing kustomization.yaml')
            apps[entry.app] = entry
    if not apps:
        raise ValueError('No services discovered')
    return apps
