"""Compare the rendered platform policy with this application's trust contract."""
from pathlib import Path
import subprocess
import sys

import yaml


def verify(directory):
    expected = yaml.safe_load((Path(__file__).resolve().parents[1] / 'deploy/signature.yaml').read_text())
    rendered = subprocess.check_output(['kubectl', 'kustomize', str(directory)], text=True)
    policies = [obj for obj in yaml.safe_load_all(rendered) if obj and
                obj.get('kind') == expected['kind'] and
                obj.get('metadata', {}).get('name') == expected['metadata']['name']]
    if policies != [expected]:
        raise SystemExit('Missing or changed verify-__APP__ policy. Review platform main before promotion.')


if __name__ == '__main__':
    verify(sys.argv[1])
