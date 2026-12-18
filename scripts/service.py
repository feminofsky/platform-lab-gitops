"""List, preview or scaffold a team service. Never contact the cluster."""
import argparse
from pathlib import Path
import shutil
import subprocess
import tempfile

from catalog import OWNERS, Service, discover, expired, ENVIRONMENTS
from check import check

ROOT = Path(__file__).resolve().parents[1]


def overlay(entry):
    # Quoting prevents valid DNS labels such as 'yes' becoming YAML booleans.
    return f"""apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization
resources:
  - ../../../../bases/http
namePrefix: {entry.name}-
labels:
  - pairs:
      team: "{entry.team}"
      service: "{entry.name}"
    includeSelectors: true
    includeTemplates: true
{entry.cost_labels}configMapGenerator:
  - name: site
    literals:
      - index.html={entry.namespace} / {entry.name}
"""


def ensure_available(root, entry):
    if entry.namespace not in OWNERS:
        raise ValueError(f'Choose a team namespace from {", ".join(OWNERS)}')
    if expired(entry.namespace):
        raise ValueError(f'{entry.namespace} has expired. Renew it in platform-lab first.')
    existing = discover(root)
    if entry.app in existing:
        raise ValueError(f'{entry.app} already exists at {existing[entry.app].folder}')
    if (root / '.git').exists():
        ignored = subprocess.run(['git', 'check-ignore', '-q', '--', str(entry.folder / 'kustomization.yaml')],
                                 cwd=root)
        if ignored.returncode == 0:
            raise ValueError('This service path is ignored by Git. Choose a different name.')
        if ignored.returncode != 1:
            ignored.check_returncode()


def onboard(root, namespace, name, *, preview):
    entry = Service(namespace, name)
    ensure_available(root, entry)
    content = overlay(entry)
    # Validate in isolation so failed renders and previews leave no service behind.
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        for directory in ('teams', 'platform', 'bases'):
            shutil.copytree(root / directory, work / directory, symlinks=True)
        folder = work / entry.folder
        folder.mkdir(parents=True)
        (folder / 'kustomization.yaml').write_text(content)
        check(work)
    if not preview:
        folder = root / entry.folder
        folder.mkdir(parents=True, exist_ok=False)
        with (folder / 'kustomization.yaml').open('x') as output:
            output.write(content)
    return entry


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='action', required=True)
    commands.add_parser('namespaces', help='List destinations and expiry dates')
    commands.add_parser('list', help='List applications declared in this checkout')
    for action in ('preview', 'new'):
        cmd = commands.add_parser(action, help='Validate an HTTP starter' if action == 'preview'
                                  else 'Write one validated HTTP starter overlay')
        cmd.add_argument('namespace', choices=sorted(OWNERS))
        cmd.add_argument('service')
    args = parser.parse_args()
    if args.action == 'namespaces':
        for ns, owner in sorted(OWNERS.items()):
            details = 'permanent'
            if ns in ENVIRONMENTS:
                _, cost, expiry = ENVIRONMENTS[ns]
                details = f'{cost} {expiry} {"expired" if expired(ns) else "active"}'
            print(ns, owner, details)
        return
    if args.action == 'list':
        print(f'{"APPLICATION":<34} {"NAMESPACE":<20} INTERNAL DNS')
        for entry in discover(ROOT).values():
            print(f'{entry.app:<34} {entry.namespace:<20} {entry.dns}')
        return
    preview = args.action == 'preview'
    entry = onboard(ROOT, args.namespace, args.service, preview=preview)
    print(f'Application   {entry.app}')
    print(f'Project       {entry.team}-services')
    print(f'Namespace     {entry.namespace}')
    print(f'Internal DNS  {entry.dns}')
    print(f'Manifest      {entry.folder}/kustomization.yaml')
    if preview:
        print('Preview only. No files written.\n')
        print(overlay(entry))
    else:
        print('Catalog validated. Open a PR to main to request deployment.')


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        raise SystemExit(f'Onboarding failed. {error}')
