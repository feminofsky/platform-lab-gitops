"""Owner-only integration between the generator, platform policy PR and GitHub App."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

import yaml

OWNER = 'feminofsky'
PLATFORM = f'{OWNER}/platform-lab'
CATALOG = f'{OWNER}/platform-lab-gitops'
ROOT = Path(__file__).resolve().parents[1]


def command(*args, cwd=None, stdin=None):
    env = dict(os.environ, GH_HOST='github.com', GH_PROMPT_DISABLED='1', GIT_TERMINAL_PROMPT='0')
    env.pop('GH_DEBUG', None)
    return subprocess.run(args, cwd=cwd, env=env, input=stdin, check=True,
                          text=True, stdout=subprocess.PIPE).stdout.strip()


def api(method, path, **payload):
    args = ['gh', 'api', '--method', method, path]
    if payload:
        args.extend(['--input', '-'])
    return json.loads(command(*args, stdin=json.dumps(payload) if payload else None))


def require_protection(repo, check):
    rules = api('GET', f'repos/{repo}/branches/main/protection')
    checks = rules.get('required_status_checks') or {}
    if (rules.get('required_pull_request_reviews') is None or
            check not in checks.get('contexts', []) or
            not rules.get('enforce_admins', {}).get('enabled')):
        raise ValueError(f'Protect {repo} main with PRs, {check} and admin enforcement first')


def read_key(path):
    if not path.is_absolute() or path.is_symlink() or not path.is_file():
        raise ValueError('Use an absolute path to a regular PEM file outside Git')
    path = path.resolve()
    if path.stat().st_mode & 0o077:
        raise ValueError('Restrict key permissions to its owner (chmod 600)')
    if any((parent / '.git').exists() for parent in path.parents):
        raise ValueError('Move the private key outside all Git working trees')
    key = path.read_text()
    command('openssl', 'rsa', '-check', '-noout', '-passin', 'pass:', stdin=key)
    return key


def prepare_policy(repo, platform):
    """Stage only one new trust document and its Kustomize registration."""
    folder = platform / 'policies/kyverno'
    index = folder / 'kustomization.yaml'
    name = f'verify-{repo.name}.yaml'
    target = folder / name
    if any(path.is_symlink() for path in (folder.parent, folder, index, target)):
        raise ValueError('Unexpected symlink in platform trust paths')
    original = index.read_text()
    config = yaml.safe_load(original)
    if target.exists() or name in config['resources']:
        raise ValueError(f'Existing policy for {repo.name}. Review it manually')
    if set(config) != {'apiVersion', 'kind', 'resources'} or config['kind'] != 'Kustomization':
        raise ValueError('Platform layout changed. Review policy registration manually')
    target.write_bytes((repo / 'deploy/signature.yaml').read_bytes())
    config['resources'].append(name)
    updated = original.rstrip() + f'\n  - {name}\n'
    if yaml.safe_load(updated) != config:
        raise ValueError('Could not safely append the new policy')
    index.write_text(updated)
    command(sys.executable, str(repo / 'scripts/check-trust.py'), str(folder))
    return [str(path.relative_to(platform)) for path in (index, target)]


def configure(repo, client_id, key):
    """Only invoked for a newly created repository, before its first PR."""
    require_protection(repo, 'verify')
    base = f'repos/{repo}'
    if (api('GET', base + '/environments')['total_count'] or
            api('GET', base + '/actions/variables')['total_count'] or
            api('GET', base + '/actions/secrets')['total_count']):
        raise ValueError('Unexpected existing environment or settings. Refusing to overwrite')
    url = base + '/environments/gitops'
    restriction = {'protected_branches': False, 'custom_branch_policies': True}
    api('PUT', url, deployment_branch_policy=restriction)
    api('POST', url + '/deployment-branch-policies', name='main', type='branch')
    policies = api('GET', url + '/deployment-branch-policies')
    branches = [(rule['type'], rule['name']) for rule in policies['branch_policies']]
    if (api('GET', url)['deployment_branch_policy'] != restriction or
            policies['total_count'] != 1 or branches != [('branch', 'main')]):
        raise ValueError('Could not verify main-only environment. Secret not installed')
    command('gh', 'secret', 'set', 'GITOPS_PRIVATE_KEY', '--repo', repo, '--env', 'gitops', stdin=key)
    command('gh', 'variable', 'set', 'GITOPS_CLIENT_ID', '--repo', repo, '--body', client_id)


def onboard(repo, language, client_id, key_path, provision):
    if os.getenv('GITHUB_ACTIONS') or os.getenv('CI'):
        raise ValueError('Run onboarding only from the owner workstation')
    if not re.fullmatch('[A-Za-z0-9_.-]{1,100}', client_id):
        raise ValueError('Expected a GitHub App client ID')
    if command('gh', 'api', 'user', '--jq', '.login') != OWNER:
        raise ValueError(f'Authenticate as {OWNER}')
    if (command('git', 'status', '--porcelain', cwd=ROOT) or
            command('git', 'rev-parse', 'HEAD', cwd=ROOT) !=
            api('GET', f'repos/{CATALOG}/commits/main')['sha']):
        raise ValueError('Run from a clean checkout of current catalog main with output under generated/')
    require_protection(CATALOG, 'catalog')
    key = read_key(key_path)
    branch = f'trust/{repo.name}'
    with TemporaryDirectory() as tmp:
        platform = Path(tmp) / 'platform'

        def git(*args):
            return command('git', '-c', 'credential.helper=', '-c', 'credential.helper=!gh auth git-credential',
                           *args, cwd=platform if platform.exists() else tmp)

        git('clone', '--depth', '1', '--branch', 'main', '--no-tags',
            f'https://github.com/{PLATFORM}.git', str(platform))
        if git('ls-remote', 'origin', 'refs/heads/' + branch):
            raise ValueError('A trust branch already exists. Review it manually')
        git('switch', '-c', branch)
        paths = prepare_policy(repo, platform)
        git('add', '--', *paths)
        if set(git('diff', '--cached', '--name-only').splitlines()) != set(paths):
            raise ValueError('Expected exactly two staged policy files')
        git('-c', f'user.name={OWNER}', '-c', f'user.email={OWNER}@users.noreply.github.com',
            'commit', '-m', f'Verify signed images for {repo.name}')

        def install(full):
            if full != f'{OWNER}/{repo.name}':
                raise ValueError('Unexpected application repository')
            configure(full, client_id, key)
            git('push', 'origin', f'HEAD:refs/heads/{branch}')
            print(command('gh', 'pr', 'create', '--repo', PLATFORM, '--base', 'main', '--head', branch,
                          '--title', f'Verify signed images for {repo.name}',
                          '--body', f'Trust only {full} delivery.yml on main for its GHCR image. '
                          'Review the rendered policy and confirm Argo CD sync before deploying the service.',
                          cwd=platform))

        provision(repo, language, before_bootstrap=install)
