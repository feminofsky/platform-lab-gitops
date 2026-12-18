"""Exercise the actual Git and Kustomize paths. No network, secrets or cluster."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from application import generate, provision
from catalog import Service
from service import overlay
import onboarding as delivery


class Delivery(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name)
        self.entry = Service('team-a-research', 'results-api')
        self.app = self.entry.app
        self.catalog = self.tmp / 'seed-catalog'
        shutil.copytree(ROOT / 'bases', self.catalog / 'bases')
        (self.catalog / 'platform').mkdir()
        seed = Service('team-a', 'web')
        folder = self.catalog / seed.folder
        folder.mkdir(parents=True)
        (folder / 'kustomization.yaml').write_text(overlay(seed))
        self.platform = self.tmp / 'platform'
        self.folder = self.platform / 'policies/kyverno'
        self.folder.mkdir(parents=True)
        (self.folder / 'kustomization.yaml').write_text(
            'apiVersion: kustomize.config.k8s.io/v1beta1\nkind: Kustomization\nresources:\n  - base.yaml\n')
        (self.folder / 'base.yaml').write_text('apiVersion: v1\nkind: ConfigMap\nmetadata: {name: baseline}\n')
        self.policy = self.folder / f'verify-{self.app}.yaml'

    def starter(self, language='go'):
        return generate(self.entry, language, self.tmp / language, self.catalog)

    def test_platform_contract_and_tampering(self):
        repo = self.starter()
        verify = [sys.executable, str(repo / 'scripts/check-trust.py'), str(self.folder)]
        delivery.prepare_policy(repo, self.platform)
        original = self.policy.read_text()
        spec = yaml.safe_load(original)['spec']
        self.assertEqual(spec['attestors'][0]['cosign']['keyless']['identities'], [{
            'issuer': 'https://token.actions.githubusercontent.com',
            'subject': f'https://github.com/feminofsky/{self.app}/.github/workflows/delivery.yml@refs/heads/main'}])
        self.assertEqual([item['glob'] for item in spec['matchImageReferences']],
                         [f'ghcr.io/feminofsky/{self.app}' + suffix for suffix in ('', ':*', '@*')])
        with self.assertRaisesRegex(ValueError, 'Existing'):
            delivery.prepare_policy(repo, self.platform)
        for before, after in [('refs/heads/main', 'refs/heads/other'), ('[Deny]', '[Audit]'),
                              ('failurePolicy: Fail', 'failurePolicy: Ignore'), ('ghcr.io/', 'other.io/')]:
            with self.subTest(before=before):
                self.policy.write_text(original.replace(before, after))
                result = subprocess.run(verify, capture_output=True, text=True)
                self.assertIn('Missing or changed', result.stderr)
                self.assertNotEqual(result.returncode, 0)
        self.policy.write_text(original)
        self.policy.unlink()
        with self.assertRaises(subprocess.CalledProcessError):
            subprocess.run(verify, check=True, capture_output=True)

    def test_workflow_separates_credentials(self):
        for language in ('node', 'python', 'go'):
            repo = self.starter(language)
            jobs = yaml.safe_load((repo / '.github/workflows/delivery.yml').read_text())['jobs']
            self.assertEqual(jobs['publish']['needs'], 'verify')
            self.assertEqual(jobs['eligibility']['needs'], 'publish')
            self.assertIn("github.ref == 'refs/heads/main'", jobs['eligibility']['if'])
            self.assertEqual(jobs['propose']['needs'], ['publish', 'eligibility'])
            self.assertEqual(jobs['propose']['environment'], 'gitops')
            self.assertEqual([name for name, job in jobs.items() if 'GITOPS_PRIVATE_KEY' in str(job)], ['propose'])
            self.assertEqual(jobs['propose']['steps'][1]['with']['repositories'], 'platform-lab-gitops')

    def test_unsafe_key_paths_and_ci(self):
        with patch.dict(os.environ, {'CI': 'true'}), patch('onboarding.command') as run:
            with self.assertRaisesRegex(ValueError, 'workstation'):
                delivery.onboard(None, 'go', 'client', None, provision)
            run.assert_not_called()
        path = self.tmp / 'sample.pem'
        path.write_text('fake')
        path.chmod(0o644)
        with self.assertRaisesRegex(ValueError, 'chmod'):
            delivery.read_key(path)
        path.chmod(0o600)
        (self.tmp / '.git').mkdir()
        with self.assertRaisesRegex(ValueError, 'outside'):
            delivery.read_key(path)

    def test_fail_closed_before_secret(self):
        for failure in ('existing', 'tag', 'wildcard', 'extra', 'unrestricted', 'no-pr'):
            def api(method, path, **payload):
                if path.endswith('/protection'):
                    return {'required_pull_request_reviews': None if failure == 'no-pr' else {},
                            'enforce_admins': {'enabled': True}, 'required_status_checks': {'contexts': ['verify']}}
                if path.endswith('/deployment-branch-policies'):
                    return {'total_count': 2 if failure == 'extra' else 1, 'branch_policies': [
                        {'type': 'tag' if failure == 'tag' else 'branch',
                         'name': '*' if failure == 'wildcard' else 'main'}]}
                if path.endswith('/gitops'):
                    return {'deployment_branch_policy': {'protected_branches': False,
                                                         'custom_branch_policies': failure != 'unrestricted'}}
                return {'total_count': int(failure == 'existing')}

            with self.subTest(failure=failure), patch('onboarding.api', api), patch('onboarding.command') as run:
                with self.assertRaises(ValueError):
                    delivery.configure('example', 'id', 'fake')
                run.assert_not_called()

    def test_bootstrap_trust_and_promotion_offline(self):
        repo = self.starter()
        env = {'GIT_CONFIG_GLOBAL': str(self.tmp / 'gitconfig'), 'GIT_CONFIG_NOSYSTEM': '1',
               'GIT_ALLOW_PROTOCOL': 'file', 'PATH': str(self.tmp) + os.pathsep + os.environ['PATH'],
               'HOME': str(self.tmp), 'CASE': str(self.tmp), 'GITHUB_ACTIONS': '', 'CI': ''}
        with patch.dict(os.environ, env, clear=True):
            self.exercise(repo)

    def exercise(self, repo):
        def git(path, *args):
            return subprocess.check_output(['git', '-C', path, *args], text=True).strip()

        git(self.tmp, 'config', '--global', 'user.name', 'Test')
        git(self.tmp, 'config', '--global', 'user.email', 'test@example.invalid')
        git(self.tmp, 'config', '--global', f'url.{self.tmp.as_uri()}/.insteadOf', 'https://github.com/feminofsky/')
        source = self.tmp / 'source'
        catalog = self.catalog
        source.mkdir()
        for path, name in [(source, self.app), (catalog, 'platform-lab-gitops'), (self.platform, 'platform-lab')]:
            git(path, 'init', '-q', '-b', 'main')
            git(path, 'add', '.')
            git(path, 'commit', '-qm', 'initial', '--allow-empty')
            git(self.tmp, 'clone', '-q', '--bare', str(path), name + '.git')
        # The stub accepts only the API calls in the intended sequence. Never record stdin.
        gh = self.tmp / 'gh'
        gh.write_text("""#!/usr/bin/env python3
import os, sys, json
from pathlib import Path
args = sys.argv[1:]
root = Path(os.environ['CASE'])
with (root/'calls').open('a') as calls:
    print(json.dumps(args), file=calls)
if args == ['api','user','--jq','.login']:
    print('feminofsky')
elif args[:2] == ['api','--method']:
    method, path = args[2:4]
    data = json.load(sys.stdin) if '--input' in args else {}
    if path.endswith('/commits/main'):
        result = {'sha':os.environ['BASE']}
    elif path == 'user/repos':
        assert not data['private']
        result = {'full_name':'feminofsky/'+data['name'], 'private':False, 'default_branch':'main'}
    elif path.endswith('/protection'):
        if method == 'PUT':
            assert data['enforce_admins'] and data['required_status_checks']['checks'][0]['context']=='verify'
        result = {'enforce_admins': {'enabled':True}, 'required_pull_request_reviews':{},
                  'required_status_checks':{'contexts':['catalog' if 'platform-lab-gitops' in path else 'verify']}}
    elif path.endswith('/deployment-branch-policies'):
        if method == 'POST':
            assert data == {'name':'main','type':'branch'}
        result = {'total_count':1, 'branch_policies':[{'type':'branch','name':'main'}]}
    elif path.endswith('/gitops'):
        result = {'deployment_branch_policy':{'protected_branches':False,'custom_branch_policies':True}}
        if method == 'PUT':
            assert data == result
    elif path.endswith(('/environments','/variables','/secrets')):
        result = {'total_count':0}
    else:
        sys.exit(1)
    print(json.dumps(result))
elif args[:2] == ['secret','set']:
    assert args[-2:] == ['--env','gitops'] and sys.stdin.read() == 'dummy-input'
elif args[:2] == ['pr','create']:
    print('https://example.invalid/pull/1')
elif args[:2] not in (['variable','set'],['pr','list']):
    sys.exit(1)
""")
        gh.chmod(0o755)
        os.environ['BASE'] = git(catalog, 'rev-parse', 'HEAD')
        with patch('onboarding.ROOT', catalog), patch('onboarding.read_key', return_value='dummy-input'):
            delivery.onboard(repo, 'go', 'demo-id', self.tmp / 'unused', provision)
        platform_git = self.tmp / 'platform-lab.git'
        self.assertEqual(set(git(platform_git, 'diff', '--name-only', 'main', f'trust/{self.app}').splitlines()),
                         {'policies/kyverno/kustomization.yaml', f'policies/kyverno/{self.policy.name}'})
        app_git = self.tmp / (self.app + '.git')
        self.assertEqual(git(app_git, 'show', 'onboard/service:.github/CODEOWNERS'), '* @feminofsky')
        self.assertIn('100755', git(app_git, 'ls-tree', 'onboard/service', 'scripts/propose.sh'))
        # Simulate an approved bootstrap merge and a signed digest from the publish job.
        git(app_git, 'update-ref', 'refs/heads/main', git(app_git, 'rev-parse', 'onboard/service'))
        sha = git(app_git, 'rev-parse', 'main')
        os.environ.update(GITHUB_SHA=sha, GITHUB_REPOSITORY='feminofsky/' + self.app, GITHUB_REF='refs/heads/main',
                          GITHUB_STEP_SUMMARY=str(self.tmp / 'summary'), APP_SLUG='test', GITHUB_RUN_ID='1')
        digest = 'sha256:' + 'a' * 64
        os.environ['RUNNER_TEMP'] = str(self.tmp)
        subprocess.run(['scripts/propose.sh', digest], cwd=repo, check=True)
        remote = self.tmp / 'platform-lab-gitops.git'
        branch = f'release/{self.app}-{sha}'
        file = str(self.entry.folder / 'kustomization.yaml')
        self.assertEqual(git(remote, 'diff', '--name-only', 'main', branch), file)
        self.assertIn(f'ghcr.io/feminofsky/{self.app}@{digest}', git(remote, 'show', f'{branch}:{file}'))
        self.assertEqual(git(remote, 'rev-parse', 'main'), os.environ['BASE'])
        calls = [json.loads(line) for line in (self.tmp / 'calls').read_text().splitlines()]
        self.assertNotIn('dummy-input', str(calls))
        self.assertEqual([c[0] for c in calls if c[0] in ('secret', 'variable')], ['secret', 'variable'])
        self.assertEqual([c[c.index('--repo')+1] for c in calls if c[:2] == ['pr', 'create']],
                         [delivery.PLATFORM, f'feminofsky/{self.app}', delivery.CATALOG])
