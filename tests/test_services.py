"""Exercise onboarding with a temporary catalog and the real Kustomize renderer."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from catalog import PERMANENT, Service, discover
from check import check
from service import onboard, overlay


class Onboarding(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        shutil.copytree(ROOT / 'bases', self.root / 'bases')
        (self.root / 'platform').mkdir()
        self.seed = Service('team-a', 'web')
        path = self.root / self.seed.folder
        path.mkdir(parents=True)
        (path / 'kustomization.yaml').write_text(overlay(self.seed))

    def test_preview_is_read_only(self):
        entry = onboard(self.root, 'team-a-research', 'results-api', preview=True)
        self.assertEqual(entry.app, 'team-a-research-results-api')
        self.assertEqual(entry.dns, 'results-api-http.team-a-research.svc.cluster.local')
        self.assertFalse((self.root / entry.folder).exists())
        self.assertEqual(list(discover(self.root)), ['team-a-web'])

    def test_same_service_in_multiple_namespaces(self):
        for namespace in PERMANENT:
            entry = onboard(self.root, namespace, 'results-api', preview=False)
            expected = Path('teams', PERMANENT[namespace], namespace, 'results-api')
            self.assertEqual(entry.folder, expected)
            self.assertEqual([f.name for f in (self.root / expected).iterdir()], ['kustomization.yaml'])
        self.assertEqual(len(check(self.root)), len(PERMANENT) + 1)

    def test_rendered_starter(self):
        entry = onboard(self.root, 'team-b', 'on', preview=False)
        manifest = subprocess.check_output(['kubectl', 'kustomize', str(self.root / entry.folder)])
        objects = {o['kind']: o for o in yaml.safe_load_all(manifest)}
        self.assertEqual(objects['Service']['metadata']['name'], 'on-http')
        self.assertEqual(objects['Service']['spec']['selector']['service'], 'on')
        pod = objects['Deployment']['spec']['template']['spec']
        self.assertTrue(pod['securityContext']['runAsNonRoot'])
        self.assertTrue(pod['containers'][0]['securityContext']['readOnlyRootFilesystem'])
        self.assertEqual(objects['Job']['metadata']['annotations']['argocd.argoproj.io/hook'], 'PostSync')

    def test_invalid_names_and_destinations(self):
        for name in ('', '../other', 'a/b', 'UPPER', '0service', 'bad-', 'a\nb', 'x' * 47):
            with self.subTest(name=name), self.assertRaises(ValueError):
                onboard(self.root, 'team-a', name, preview=False)
        for ns in ('platform-tools', 'kube-system', '../team-a'):
            with self.subTest(ns=ns), self.assertRaises(ValueError):
                onboard(self.root, ns, 'test', preview=False)
        self.assertEqual(len(discover(self.root)), 1)

    def test_no_overwrite_or_ambiguous_application_names(self):
        original = (self.root / self.seed.folder / 'kustomization.yaml')
        before = original.read_bytes()
        with self.assertRaisesRegex(ValueError, 'already exists'):
            onboard(self.root, 'team-a', 'web', preview=False)
        self.assertEqual(original.read_bytes(), before)
        onboard(self.root, 'team-a-research', 'jobs', preview=False)
        with self.assertRaisesRegex(ValueError, 'already exists'):
            onboard(self.root, 'team-a', 'research-jobs', preview=False)

    def test_existing_wrong_owner_and_symlink_fail(self):
        wrong = self.root / 'teams/team-b/team-a/sample'
        wrong.mkdir(parents=True)
        with self.assertRaisesRegex(ValueError, 'belongs under'):
            discover(self.root)
        shutil.rmtree(self.root / 'teams/team-b')
        (self.root / 'teams/team-b').symlink_to(self.root / 'platform')
        with self.assertRaisesRegex(ValueError, 'symlinks'):
            onboard(self.root, 'team-b', 'sample', preview=False)
        self.assertFalse((self.root / 'platform/team-b').exists())

    def test_validation_failure_leaves_no_files(self):
        service = self.root / 'bases/http/service.yaml'
        service.write_text(service.read_text().replace('ClusterIP', 'LoadBalancer'))
        with self.assertRaisesRegex(ValueError, 'internal Services'):
            onboard(self.root, 'team-b', 'bad', preview=False)
        self.assertFalse((self.root / 'teams/team-b').exists())

    def test_forms_accept_namespace_names_for_server_side_validation(self):
        for workflow in ('onboard', 'application'):
            flow = yaml.safe_load((ROOT / f'.github/workflows/{workflow}.yml').read_text())
            inputs = flow.get('on', flow.get(True))['workflow_dispatch']['inputs']
            self.assertEqual(inputs['namespace']['type'], 'string')
            self.assertTrue(inputs['namespace']['required'])
