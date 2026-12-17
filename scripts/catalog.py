"""Paths and names shared by service onboarding and catalog validation."""
from dataclasses import dataclass
from pathlib import Path
import re

# Mirrors the namespaces granted in platform-lab's AppProjects.
OWNERS = {'team-a': 'team-a', 'team-a-research': 'team-a', 'team-b': 'team-b'}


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
