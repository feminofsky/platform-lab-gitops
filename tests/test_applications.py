"""Test generated repositories without publishing or connecting to a cluster."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from application import generate, package, provision
from catalog import Service
from service import overlay


class Applications(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        shutil.copytree(ROOT / 'bases', self.root / 'bases')
        (self.root / 'platform').mkdir()
        self.seed = Service('team-b', 'portal')
        folder = self.root / self.seed.folder
        folder.mkdir(parents=True)
        (folder / 'kustomization.yaml').write_text(overlay(self.seed))
        self.entry = Service('team-a-research', 'results-api')

    def test_preview_archives(self):
        for lang, source in [('python', 'server.py'), ('node', 'server.mjs'), ('go', 'main.go')]:
            with self.subTest(lang=lang):
                repo = generate(self.entry, lang, self.root / lang, self.root)
                with tarfile.open(package(repo)) as archive:
                    files = archive.getnames()
                    self.assertIn(f'{repo.name}/{source}', files)
                    self.assertIn(f'{repo.name}/.github/workflows/delivery.yml', files)
                    self.assertTrue(archive.getmember(f'{repo.name}/scripts/publish.sh').mode & 0o111)
                self.assertFalse((self.root / self.entry.folder).exists())
                self.assertNotIn('__APP__', (repo / 'README.md').read_text())
                self.assertIn('team-a-research-results-api', (repo / 'Dockerfile').read_text())
                with self.assertRaises(ValueError):
                    generate(self.entry, lang, self.root / lang, self.root)

    def test_digest_only_and_hook_preserved(self):
        repo = generate(self.entry, 'node', self.root, self.root)
        for invalid in ['latest', 'sha256:ff', 'v1.2.3']:
            result = subprocess.run(['scripts/render.sh', invalid], cwd=repo, capture_output=True)
            self.assertNotEqual(result.returncode, 0)
        digest = 'sha256:' + 'f' * 64
        folder = self.root / self.entry.folder
        folder.mkdir(parents=True)
        data = subprocess.check_output(['scripts/render.sh', digest], cwd=repo)
        (folder / 'kustomization.yaml').write_bytes(data)
        rendered = subprocess.check_output(['kubectl', 'kustomize', str(folder)])
        objects = {o['kind']: o for o in yaml.safe_load_all(rendered)}
        server = objects['Deployment']['spec']['template']['spec']['containers'][0]
        self.assertEqual(server['image'], f'ghcr.io/feminofsky/{repo.name}@{digest}')
        self.assertNotIn('command', server)
        self.assertEqual(server['readinessProbe']['httpGet']['path'], '/readyz')
        self.assertEqual(objects['Job']['metadata']['annotations']['argocd.argoproj.io/hook'], 'PostSync')

    def test_block_reserved_and_existing_paths(self):
        for entry in [self.seed, Service('platform-tools', 'api')]:
            with self.assertRaises(ValueError):
                generate(entry, 'go', self.root, self.root)
        with self.assertRaisesRegex(ValueError, 'ignored'):
            generate(Service('team-a', 'secrets'), 'go', self.root, ROOT)

    def test_no_creation_from_actions(self):
        with patch.dict(os.environ, {'GITHUB_ACTIONS': 'true'}), patch('subprocess.check_output') as gh:
            with self.assertRaisesRegex(ValueError, 'workstation'):
                provision(self.root / self.entry.app, 'go')
            gh.assert_not_called()

    def test_wrong_account_stops_before_creation(self):
        with patch.dict(os.environ, {'GITHUB_ACTIONS': '', 'CI': ''}), patch('subprocess.run') as run, \
                patch('subprocess.check_output', return_value='other'):
            with self.assertRaisesRegex(ValueError, 'Authenticate'):
                provision(self.root / self.entry.app, 'python')
            run.assert_not_called()
