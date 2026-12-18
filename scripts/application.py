"""Build an application repository locally or explicitly open its first GitHub PR."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
from tempfile import TemporaryDirectory

from catalog import ENVIRONMENTS, OWNERS, Service
from service import ensure_available
from check import check

ROOT = Path(__file__).resolve().parents[1]
OWNER = 'feminofsky'
LANGUAGES = {
    'go': ('Go 1.27.5 and a C compiler', 'go test -race ./...', 'go run .',
           ['go.mod', 'main.go', 'main_test.go']),
    'python': ('Python 3.14', 'python3 -m unittest -v', 'python3 server.py',
               ['server.py', 'test_server.py']),
    'node': ('Node.js 24', 'node --test', 'node server.mjs',
             ['package.json', 'server.mjs', 'server.test.mjs']),
}
# Use an explicit file list so local files, credentials and generated artifacts never ship.
COMMON = ['.github/CODEOWNERS', '.github/workflows/delivery.yml', '.gitignore',
          'Makefile', 'README.md', 'deploy/kustomization.yaml.tmpl', 'deploy/signature.yaml',
          'scripts/preview.py', 'scripts/preview-ci.sh',
          'scripts/check-trust.py', 'scripts/check-image.sh',
          'scripts/publish.sh', 'scripts/propose.sh', 'scripts/render.sh']


def generate(entry, language, out, catalog=ROOT):
    ensure_available(catalog, entry)
    # The output is always a new directory, never a merge with developer files.
    target = out / entry.app
    if target.exists() or target.is_symlink():
        raise ValueError(f'Output already exists: {target}')
    runtime, test, run, sources = LANGUAGES[language]
    values = {'APP': entry.app, 'TEAM': entry.team, 'NAME': entry.name, 'NS': entry.namespace,
              'COST': ENVIRONMENTS[entry.namespace][1] if entry.namespace in ENVIRONMENTS else 'lab',
              'COSTLABELS': entry.cost_labels, 'LANG': language, 'RUNTIME': runtime, 'TEST': test, 'RUN': run}
    out.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out) as tmp:
        work = Path(tmp)
        repo = work / entry.app
        for group, files in [('common', COMMON), (language, ['Dockerfile', '.dockerignore', *sources])]:
            for name in files:
                source = ROOT / 'templates/application' / group / name
                if source.is_symlink() or not source.resolve().is_relative_to(ROOT.resolve()):
                    raise ValueError(f'Unexpected template path: {source}')
                content = re.sub(r'__([A-Z]+)__', lambda m: values[m[1]] if m[1] != 'DIGEST' else m[0],
                                 source.read_text())
                dst = repo / name
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_text(content)
                dst.chmod(0o755 if name.endswith('.sh') else 0o644)

        # Test the real digest renderer in a temporary copy. No placeholder goes into Git.
        for directory in ('teams', 'platform', 'bases'):
            shutil.copytree(catalog / directory, work / directory, symlinks=True)
        proposed = work / entry.folder
        proposed.mkdir(parents=True)
        manifest = subprocess.check_output(['bash', 'scripts/render.sh', 'sha256:' + '1' * 64],
                                           cwd=repo, text=True)
        if f'ghcr.io/{OWNER}/{entry.app}@sha256:' not in manifest:
            raise ValueError('Unexpected image repository')
        (proposed / 'kustomization.yaml').write_text(manifest)
        check(work)
        if target.exists() or target.is_symlink():
            raise ValueError(f'Output already exists: {target}')
        repo.rename(target)
    return target


def package(repo):
    archive = repo.with_name(repo.name + '.tar.gz')
    with tarfile.open(archive, 'x:gz') as bundle:
        bundle.add(repo, arcname=repo.name)
    return archive


def provision(repo, language, *, before_bootstrap=None):
    """Create only a fresh owner repository. No edits to existing repositories."""
    if os.getenv('GITHUB_ACTIONS') or os.getenv('CI'):
        raise ValueError('Public repository creation runs only on the owner workstation')
    env = dict(os.environ, GH_HOST='github.com', GIT_TERMINAL_PROMPT='0')
    env.pop('GH_DEBUG', None)
    full = f'{OWNER}/{repo.name}'

    def api(method, endpoint, **data):
        result = subprocess.run(['gh', 'api', '--method', method, endpoint, '--input', '-'],
                                input=json.dumps(data), capture_output=True, text=True, env=env)
        if result.returncode:
            raise RuntimeError(f'{method} {endpoint} failed. {result.stderr.strip()}')
        return json.loads(result.stdout)

    login = subprocess.check_output(['gh', 'api', 'user', '--jq', '.login'], env=env, text=True).strip()
    if login != OWNER:
        raise ValueError(f'Authenticate as {OWNER} with GitHub CLI before creating repositories')
    created = api('POST', 'user/repos', name=repo.name, private=False, auto_init=True,
                  description=f'Platform lab HTTP service {repo.name}')
    if created['full_name'] != full or created['private']:
        raise ValueError('Unexpected GitHub owner or visibility')
    print(f'Created https://github.com/{full}. If setup stops, inspect this new repo before retrying.')
    if created['default_branch'] != 'main':
        api('POST', f"repos/{full}/branches/{created['default_branch']}/rename", new_name='main')
    api('PUT', f'repos/{full}/branches/main/protection', enforce_admins=True, restrictions=None,
        required_status_checks={'strict': False, 'checks': [{'context': 'verify', 'app_id': 15368}]},
        required_pull_request_reviews={'required_approving_review_count': 0})
    if before_bootstrap:
        before_bootstrap(full)
    with TemporaryDirectory() as tmp:
        checkout = Path(tmp) / 'checkout'

        def git(*args):
            subprocess.run(['git', '-c', 'credential.helper=', '-c', 'credential.helper=!gh auth git-credential',
                            *args], cwd=tmp, env=env, check=True)

        git('clone', '--branch', 'main', '--depth', '1', f'https://github.com/{full}.git', 'checkout')
        git('-C', 'checkout', 'switch', '-c', 'onboard/service')
        for name in [*COMMON, 'Dockerfile', '.dockerignore', *LANGUAGES[language][3]]:
            src = repo / name
            if src.is_symlink() or not src.resolve().is_relative_to(repo.resolve()):
                raise ValueError(f'Unexpected generated path: {src}')
            (checkout / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, checkout / name)
        git('-C', 'checkout', 'add', '-A')
        git('-C', 'checkout', '-c', f'user.name={OWNER}', '-c', f'user.email={OWNER}@users.noreply.github.com',
            'commit', '-m', f'Bootstrap {repo.name}')
        git('-C', 'checkout', 'push', 'origin', 'HEAD:refs/heads/onboard/service')
        subprocess.run(['gh', 'pr', 'create', '--repo', full, '--base', 'main', '--head', 'onboard/service',
                        '--title', f'Bootstrap {repo.name}', '--body',
                        'Review the starter and verify check before merging. Main publishes a signed GHCR image.'],
                       check=True, cwd=checkout, env=env)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('namespace', choices=sorted(OWNERS))
    parser.add_argument('name')
    parser.add_argument('language', choices=sorted(LANGUAGES))
    parser.add_argument('--out', type=Path, default=ROOT / 'generated')
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--onboard-public', action='store_true',
                       help='Create a protected public repo, configure delivery and propose platform trust')
    parser.add_argument('--client-id', help='Dedicated GitHub App client ID')
    parser.add_argument('--app-key', type=Path, help='Absolute path to a private PEM outside Git')
    modes.add_argument('--create-public', action='store_true',
                        help='Create a new public personal repository and open a bootstrap PR using gh')
    args = parser.parse_args()
    if args.onboard_public:
        if not args.client_id or not args.app_key:
            parser.error('--onboard-public requires --client-id and --app-key')
    elif args.client_id or args.app_key:
        parser.error('App settings require --onboard-public')
    entry = Service(args.namespace, args.name)
    out = args.out.resolve()
    if any(out.is_relative_to(ROOT / d) for d in ('teams', 'platform', 'bases', '.git', 'templates')):
        raise ValueError('Choose an output directory outside the managed catalog paths')
    if (out / (entry.app + '.tar.gz')).exists():
        raise ValueError('Archive already exists. Choose another --out directory.')
    repo = generate(entry, args.language, out)
    print(f'Source: {repo}\nArchive: {package(repo)}')
    print(f'Repository: {OWNER}/{entry.app}\nCatalog: {entry.folder}/kustomization.yaml')
    if args.onboard_public:
        from onboarding import onboard
        onboard(repo, args.language, args.client_id, args.app_key, provision)
    elif args.create_public:
        provision(repo, args.language)


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as err:
        raise SystemExit(f'Application setup stopped. {err}')
