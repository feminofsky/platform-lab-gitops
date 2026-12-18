"""Platform data drives both generators and PR expiry enforcement."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from application import generate
import catalog
from check import check, check_expired_changes
from service import onboard, overlay


class EnvironmentAccess(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.apps = self.root / 'gitops/apps'
        self.apps.mkdir(parents=True)
        self.ns = 'team-b-env-genomics'
        self.now = datetime.now(timezone.utc).date()
        self.data = [{'kind': 'Namespace', 'metadata': {'name': name, 'labels': {'platform/team': team[-1]}}}
                     for name, team in catalog.PERMANENT.items()]
        self.data.append({'kind': 'Namespace', 'metadata': {
            'name': self.ns, 'labels': {'platform/team': 'b', 'team': 'team-b', 'cost-centre': 'science-42',
                                        'platform-lab.dev/managed': 'self-service'},
            'annotations': {'platform-lab.dev/expires-on': str(self.now + timedelta(days=7))}}})
        self.projects = [{'kind': 'AppProject', 'metadata': {'name': team + '-services'},
                          'spec': {'destinations': [{'namespace': ns, 'server': 'https://kubernetes.default.svc'}
                                                    for ns in namespaces]}}
                         for team, namespaces in [('team-a', ['team-a', 'team-a-research']),
                                                  ('team-b', ['team-b', self.ns])]]
        shutil.copytree(ROOT / 'bases', self.root / 'bases')
        (self.root / 'platform').mkdir()
        seed = catalog.Service('team-a', 'web')
        folder = self.root / seed.folder
        folder.mkdir(parents=True)
        (folder / 'kustomization.yaml').write_text(overlay(seed))

    def read(self):
        (self.apps / 'team-namespaces.yaml').write_text(yaml.safe_dump_all(self.data))
        (self.apps / 'catalog-projects.yaml').write_text(yaml.safe_dump_all(self.projects))
        return catalog.inventory(self.root)

    def grant(self):
        info = self.read()
        for mapping, extra in ((catalog.ENVIRONMENTS, info), (catalog.OWNERS, {self.ns: info[self.ns][0]})):
            ctx = patch.dict(mapping, extra)
            ctx.start()
            self.addCleanup(ctx.stop)

    def test_exact_project_and_owner(self):
        self.assertEqual(self.read()[self.ns][:2], ('team-b', 'science-42'))
        dest = self.projects[1]['spec']['destinations'].pop()
        with self.assertRaises(ValueError):
            self.read()
        self.projects[0]['spec']['destinations'].append(dest)
        with self.assertRaises(ValueError):
            self.read()
        self.projects[1]['spec']['destinations'].append(dest)
        with self.assertRaises(ValueError):
            self.read()
        self.projects[0]['spec']['destinations'].pop()
        self.data[-1]['metadata']['labels']['cost-centre'] = 'bad\nvalue'
        with self.assertRaises(ValueError):
            self.read()

    def test_cost_and_project_for_both_generators(self):
        self.grant()
        entry = catalog.Service(self.ns, 'api')
        repo = generate(entry, 'go', self.root / 'output', self.root)
        text = subprocess.check_output(['scripts/render.sh', 'sha256:' + 'a' * 64], cwd=repo, text=True)
        self.assertIn('cost-centre: "science-42"', text)
        static = onboard(self.root, self.ns, 'demo', preview=False)
        self.assertEqual(static.team, 'team-b')
        self.assertEqual(len(check(self.root)), 2)
        path = self.root / static.folder / 'kustomization.yaml'
        path.write_text(path.read_text().replace('science-42', 'other'))
        with self.assertRaisesRegex(ValueError, 'wrong environment cost'):
            check(self.root)

    def test_expiry_midnight_blocks_additions_and_updates_but_allows_drain(self):
        self.data[-1]['metadata']['annotations']['platform-lab.dev/expires-on'] = str(self.now)
        self.grant()
        with self.assertRaisesRegex(ValueError, 'expired'):
            onboard(self.root, self.ns, 'new', preview=True)
        with self.assertRaisesRegex(ValueError, 'expired'):
            generate(catalog.Service(self.ns, 'api'), 'go', self.root / 'out', self.root)
        with self.assertRaisesRegex(ValueError, 'expired'):
            check_expired_changes([f'teams/team-b/{self.ns}/api/kustomization.yaml'])
        check_expired_changes(['teams/team-b/team-b/portal/kustomization.yaml'])
        check_expired_changes([])
