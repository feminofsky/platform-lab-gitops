"""Exercise generated previews without Docker, credentials or an active cluster."""
from importlib.util import module_from_spec, spec_from_file_location
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import catalog
from application import generate
from service import overlay


class Previews(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        root = Path(tmp.name)
        shutil.copytree(ROOT / 'bases', root / 'bases')
        (root / 'platform').mkdir()
        seed = catalog.Service('team-a', 'web')
        (root / seed.folder).mkdir(parents=True)
        (root / seed.folder / 'kustomization.yaml').write_text(overlay(seed))
        cls.repo = generate(catalog.Service('team-b', 'results-api'), 'go', root / 'out', root)
        spec = spec_from_file_location('preview', cls.repo / 'scripts/preview.py')
        cls.preview = module_from_spec(spec)
        spec.loader.exec_module(cls.preview)

    def test_ttl_identity_and_boundaries(self):
        p = self.preview
        name = p.namespace('123')
        self.assertNotEqual(name, p.namespace('123'))
        for bad in ['0', '-1', 'main', '../lab', '123\n', '1' * 20]:
            with self.assertRaises(ValueError):
                p.namespace(bad)
        for ttl in (0, 59, 3601):
            with self.assertRaises(ValueError):
                p.resources(name, 'service:amd64', ttl)
        ns, objs = p.resources(name, 'service:amd64', 300)
        labels = ns['metadata']['labels']
        self.assertEqual((labels['team'], labels['pull-request'], labels['cost-centre']), ('team-b','123','lab'))
        self.assertEqual(labels['pod-security.kubernetes.io/enforce'], 'restricted')
        specs = {obj['metadata']['name']: obj['spec'] for obj in objs}
        self.assertEqual(specs['preview']['type'], 'ClusterIP')
        self.assertEqual(specs['deny'], {'podSelector': {}, 'policyTypes': ['Ingress', 'Egress']})
        self.assertEqual(specs['server']['containers'][0]['imagePullPolicy'], 'Never')
        self.assertTrue(specs['server']['containers'][0]['volumeMounts'][0]['readOnly'])
        self.assertNotIn('volumes', specs['probe'])
        for role in ('server', 'probe'):
            self.assertFalse(specs[role]['automountServiceAccountToken'])
            self.assertEqual(specs[role]['activeDeadlineSeconds'], 300)
            self.assertEqual(specs[role]['restartPolicy'], 'Never')
            self.assertTrue(specs[role]['containers'][0]['securityContext']['readOnlyRootFilesystem'])

    def test_cleanup_on_failure_and_no_adoption(self):
        p = self.preview
        name = p.namespace('8')
        with patch.object(p, 'run', return_value=name) as run:
            with self.assertRaisesRegex(RuntimeError, 'reuse'), p.cluster(name, 'tmp'):
                self.fail('Existing cluster adopted')
            run.assert_called_once_with('kind', 'get', 'clusters')
        with patch.object(p, 'run', side_effect=['', '', 'kind-' + name, '', '', '']) as run:
            with self.assertRaisesRegex(RuntimeError, 'unhealthy'), p.cluster(name, 'tmp'):
                raise RuntimeError('unhealthy')
            self.assertEqual(run.call_args_list[-2].args,
                             ('kind', 'delete', 'cluster', '--name', name, '--kubeconfig', 'tmp'))
        with patch.object(p, 'run') as run:
            with self.assertRaises(ValueError), p.cluster('platform-lab', 'tmp'):
                self.fail()
            run.assert_not_called()

    def test_wrong_revision_rejected(self):
        ok = json.dumps({'status': 'ok'})
        result = json.dumps({'service': 'results-api', 'revision': 'wrong'})
        with patch.object(self.preview, 'run', side_effect=[ok, ok, result]):
            with self.assertRaisesRegex(RuntimeError, 'revision'):
                self.preview.verify_http(['kubectl'], 'preview', 'right')

    def test_measurements_and_rates(self):
        p = self.preview
        with patch.dict(os.environ, {}, clear=True):
            self.assertIsNone(p.rates())
            os.environ['PREVIEW_VCPU_HOUR_GBP'] = 'nan'
            os.environ['PREVIEW_GIB_HOUR_GBP'] = '1'
            with self.assertRaises(ValueError):
                p.rates()
            os.environ['PREVIEW_VCPU_HOUR_GBP'] = '2'
            self.assertIn('£0.16250000', p.report('example', 'a'*40, 3600, (4, 5), p.rates()))
        self.assertIn('unpriced', p.report('example', 'a'*40, 3600, (4, 5), None))

    def test_only_pr_builds_have_previews(self):
        jobs = yaml.safe_load((self.repo / '.github/workflows/delivery.yml').read_text())['jobs']
        steps = jobs['image']['steps']
        step, = [step for step in steps if 'preview-ci.sh' in step.get('run', '')]
        self.assertEqual(step['if'], "github.event_name == 'pull_request' && matrix.arch == 'amd64'")
        self.assertNotIn('secrets.', str(jobs['image']))
        self.assertNotIn('environment', jobs['image'])
        self.assertIn('image', jobs['verify']['needs'])
