"""An isolated, single-use Kubernetes preview of one HTTP service."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import re
import secrets
import select
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from urllib.request import build_opener, ProxyHandler

APP, SERVICE, TEAM, COST = '__APP__', '__NAME__', '__TEAM__', '__COST__'
NODE = 'kindest/node:v1.37.0@sha256:a1ed56cfb0e7b93589bdf97c8cd566405a265939e3620fc4f5de89adff580ae5'
PROBE = 'busybox:1.37.0@sha256:adfef5f4800c15bc6e1abf1ea2c6545cf9b4584b28d35014f5b9cd9569b17cdb'
SECURE = {'allowPrivilegeEscalation': False, 'readOnlyRootFilesystem': True, 'capabilities': {'drop': ['ALL']}}
CPU_M, MEMORY_MIB = 50, 64


def run(*args, stdin=None, timeout=90):
    return subprocess.check_output(args, input=stdin, text=True, timeout=timeout).strip()


def namespace(number):
    if not re.fullmatch('[1-9][0-9]{0,11}', number):
        raise ValueError('Expected a positive PR number')
    return f'pr-{number}-{secrets.token_hex(5)}'


def resources(name, image, ttl):
    if not 60 <= ttl <= 3600:
        raise ValueError('Preview TTL must be between 60 and 3600 seconds')
    labels = {'team': TEAM, 'cost-centre': COST, 'app.kubernetes.io/name': APP,
              'preview-id': name, 'pull-request': name.split('-')[1]}

    def obj(kind, key, spec, role=None):
        meta = {'name': key, 'labels': dict(labels)}
        if role:
            meta['labels']['role'] = role
        return {'apiVersion': 'networking.k8s.io/v1' if kind == 'NetworkPolicy' else 'v1',
                'kind': kind, 'metadata': meta, 'spec': spec}

    ns = obj('Namespace', name, {})
    ns['metadata']['labels']['pod-security.kubernetes.io/enforce'] = 'restricted'
    quota = obj('ResourceQuota', 'budget', {'hard': {'pods': '2', 'requests.cpu': '200m',
                'requests.memory': '256Mi', 'limits.cpu': '1', 'limits.memory': '512Mi'}})
    deny = obj('NetworkPolicy', 'deny', {'podSelector': {}, 'policyTypes': ['Ingress', 'Egress']})
    server = {'matchLabels': {'role': 'server'}}
    client = {'matchLabels': {'role': 'probe'}}
    ports = [{'port': 8080, 'protocol': 'TCP'}]
    ingress = obj('NetworkPolicy', 'probe-in', {'podSelector': server, 'policyTypes': ['Ingress'],
                  'ingress': [{'from': [{'podSelector': client}], 'ports': ports}]})
    egress = obj('NetworkPolicy', 'probe-out', {'podSelector': client, 'policyTypes': ['Egress'],
                 'egress': [{'to': [{'podSelector': server}], 'ports': ports},
                            {'to': [{'namespaceSelector': {'matchLabels': {'kubernetes.io/metadata.name': 'kube-system'}},
                                     'podSelector': {'matchLabels': {'k8s-app': 'kube-dns'}}}],
                             'ports': [{'port': 53, 'protocol': p} for p in ('UDP', 'TCP')]}]})
    service = obj('Service', 'preview', {'type': 'ClusterIP', 'selector': server['matchLabels'],
                  'ports': [{'name': 'http', 'port': 80, 'targetPort': 8080}]})
    common = {'restartPolicy': 'Never', 'automountServiceAccountToken': False, 'activeDeadlineSeconds': ttl,
              'terminationGracePeriodSeconds': 2, 'enableServiceLinks': False,
              'securityContext': {'runAsNonRoot': True, 'runAsUser': 65532, 'runAsGroup': 65532,
                                  'fsGroup': 65532, 'seccompProfile': {'type': 'RuntimeDefault'}}}
    small = {'requests': {'cpu': '10m', 'memory': '16Mi'}, 'limits': {'cpu': '100m', 'memory': '32Mi'}}
    mount = {'name': 'fixture', 'mountPath': '/var/run/preview', 'readOnly': True}
    init = {'name': 'check-fixture', 'image': PROBE, 'securityContext': SECURE, 'resources': small,
            'volumeMounts': [mount], 'command': ['sh', '-ec', 'test "$(wc -c < /var/run/preview/token)" -eq 64']}
    app = {'name': 'app', 'image': image, 'imagePullPolicy': 'Never', 'securityContext': SECURE,
           'volumeMounts': [mount], 'ports': [{'containerPort': 8080}],
           'resources': {'requests': {'cpu': f'{CPU_M}m', 'memory': f'{MEMORY_MIB}Mi'},
                         'limits': {'cpu': '500m', 'memory': '256Mi'}},
           'readinessProbe': {'httpGet': {'path': '/readyz', 'port': 8080}, 'periodSeconds': 2},
           'livenessProbe': {'httpGet': {'path': '/healthz', 'port': 8080}, 'periodSeconds': 5}}
    pod = obj('Pod', 'server', {**common, 'containers': [app], 'initContainers': [init],
              'volumes': [{'name': 'fixture', 'secret': {'secretName': 'fixture', 'defaultMode': 0o440}}]}, 'server')
    probe = obj('Pod', 'probe', {**common, 'containers': [{'name': 'client', 'image': PROBE,
                'command': ['sleep', str(ttl + 30)], 'securityContext': SECURE, 'resources': small}]}, 'probe')
    return ns, [quota, deny, ingress, egress, service, pod, probe]


def rates():
    values = [os.getenv(key, '') for key in ('PREVIEW_VCPU_HOUR_GBP', 'PREVIEW_GIB_HOUR_GBP')]
    if not any(values):
        return None
    pair = tuple(map(float, values))
    if not all(math.isfinite(v) and 0 <= v <= 10000 for v in pair):
        raise ValueError('Invalid preview rates')
    return pair


def report(name, revision, elapsed, stats, price):
    hours = elapsed / 3600
    cpu = CPU_M / 1000 * hours
    memory = MEMORY_MIB / 1024 * hours
    estimate = f'£{cpu * price[0] + memory * price[1]:.8f}' if price else 'unpriced'
    return (f'### {APP} · {name}\n\n'
            f'Owner `{TEAM}` · cost centre `{COST}` · revision `{revision[:12]}`\n\n'
            f'Internal endpoint `http://preview.{name}.svc.cluster.local` during the run only. '
            'DNS, HTTP identity, health, readiness and secret mount passed.\n\n'
            f'Sampled application usage after {elapsed:.1f}s — {stats[0]:.4f} CPU seconds, '
            f'{stats[1]:.2f} MiB working set.\n\n'
            f'Requests over that interval — {cpu:.7f} vCPU-hours, {memory:.7f} GiB-hours. '
            f'Estimated reservation cost {estimate}. Excludes cluster and CI overhead.')


@contextmanager
def cluster(name, config):
    if not re.fullmatch(r'pr-[1-9][0-9]{0,11}-[0-9a-f]{10}', name):
        raise ValueError('Unsafe preview cluster name')
    if name in run('kind', 'get', 'clusters').splitlines():
        raise RuntimeError('Refusing to reuse an existing cluster')
    try:
        run('kind', 'create', 'cluster', '--name', name, '--image', NODE, '--kubeconfig', config,
            '--config', '-', '--wait', '0s', timeout=240,
            stdin='kind: Cluster\napiVersion: kind.x-k8s.io/v1alpha4\nnetworking:\n  disableDefaultCNI: true\n')
        if run('kubectl', '--kubeconfig', config, 'config', 'current-context') != 'kind-' + name:
            raise RuntimeError('Unexpected Kubernetes context')
        run('helm', 'install', 'cilium', 'oci://quay.io/cilium/charts/cilium', '--version', '1.20.5',
            '--kubeconfig', config, '--kube-context', 'kind-' + name, '--namespace', 'kube-system',
            '--set', 'ipam.mode=kubernetes,operator.replicas=1', '--wait', '--timeout', '5m', timeout=330)
        yield ['kubectl', '--kubeconfig', config, '--context', 'kind-' + name, '-n', name]
    finally:
        run('kind', 'delete', 'cluster', '--name', name, '--kubeconfig', config, timeout=120)
        if name in run('kind', 'get', 'clusters').splitlines():
            raise RuntimeError(f'Cleanup failed for {name}')
        print('Verified cluster removal:', name)


def verify_http(k, name, revision):
    url = f'http://preview.{name}.svc.cluster.local'
    for path in ['/readyz', '/healthz', '/']:
        # EndpointSlices and the CNI may converge a few seconds after readiness.
        for attempt in range(5):
            try:
                response = run(*k, 'exec', 'probe', '--', 'wget', '-q', '-T', '4', '-O', '-', url + path, timeout=12)
                break
            except subprocess.CalledProcessError:
                if attempt == 4:
                    raise
                time.sleep(2)
        data = json.loads(response)
        if path == '/':
            if data.get('service') != SERVICE or data.get('revision') != revision:
                raise RuntimeError('Wrong application or revision')
        elif data.get('status') != 'ok':
            raise RuntimeError(f'Unhealthy {path}')


def sample(k, name):
    pod = json.loads(run(*k, 'get', 'pod', 'server', '-o', 'json'))
    node = pod['spec']['nodeName']
    for _ in range(12):
        summary = json.loads(run(*k, 'get', '--raw', f'/api/v1/nodes/{node}/proxy/stats/summary'))
        for item in summary['pods']:
            if item['podRef']['uid'] != pod['metadata']['uid'] or item['podRef']['namespace'] != name:
                continue
            for container in item['containers']:
                if container['name'] == 'app':
                    cpu = container.get('cpu', {}).get('usageCoreNanoSeconds')
                    memory = container.get('memory', {}).get('workingSetBytes')
                    if cpu is not None and memory is not None:
                        start = datetime.fromisoformat(pod['status']['startTime'].replace('Z', '+00:00'))
                        return (datetime.now(timezone.utc) - start).total_seconds(), (cpu / 1e9, memory / 2**20)
        time.sleep(2)
    raise RuntimeError('Kubelet did not report usage for this Pod UID')


def interactive(k, seconds):
    proc = subprocess.Popen([*k, 'port-forward', '--address', '127.0.0.1', 'service/preview', ':80'],
                            stdout=subprocess.PIPE, text=True)
    try:
        if not select.select([proc.stdout], [], [], 15)[0]:
            raise RuntimeError('Timed out waiting for port forward')
        match = re.search(r'127\.0\.0\.1:(\d+)', proc.stdout.readline())
        if not match:
            raise RuntimeError('No loopback endpoint')
        url = 'http://127.0.0.1:' + match[1]
        with build_opener(ProxyHandler({})).open(url + '/readyz', timeout=5) as response:
            if json.load(response)['status'] != 'ok':
                raise RuntimeError('Loopback endpoint is not ready')
        if not seconds:
            print('Loopback readiness check passed')
            return
        print(f'Open {url} for up to {seconds}s. Ctrl-C tears down the preview.', flush=True)
        try:
            end = time.monotonic() + seconds
            while time.monotonic() < end:
                if select.select([proc.stdout], [], [], max(0, end - time.monotonic()))[0]:
                    if not proc.stdout.readline():
                        raise RuntimeError('Preview tunnel closed early')
        except KeyboardInterrupt:
            print('Closing interactive preview')
    finally:
        proc.terminate()
        proc.wait(timeout=10)


def preview(args):
    name = namespace(os.environ['PR_NUMBER'] if args.ci else args.pr)
    price = rates()
    ttl = 90 if args.test_deadline else (300 if args.ci else args.minutes * 60)
    print('Preparing isolated cluster', name)
    with TemporaryDirectory() as work:
        config = str(Path(work) / 'config')
        os.environ['KUBECONFIG'] = config
        if args.ci:
            revision = os.environ['GITHUB_SHA']
            image = 'service:amd64'
            if not Path('dist/image.tar').is_file() or os.getenv('GITHUB_EVENT_NAME') != 'pull_request':
                raise ValueError('Expected the scanned archive from the PR build')
        else:
            revision = run('git', 'rev-parse', 'HEAD')
            image = f'preview:{name}'
            run('docker', 'build', '--build-arg', 'REVISION=' + revision, '-t', image, '.', timeout=420)
        try:
            if not args.ci:
                run('trivy', 'image', '--image-src', 'docker', '--scanners', 'vuln',
                    '--severity', 'HIGH,CRITICAL', '--exit-code', '1', image, timeout=300)
            if not re.fullmatch('[0-9a-f]{40}', revision):
                raise ValueError('Invalid revision')
            ns, objects = resources(name, image, ttl)
            with cluster(name, config) as k:
                if args.ci:
                    run('kind', 'load', 'image-archive', 'dist/image.tar', '--name', name)
                else:
                    run('kind', 'load', 'docker-image', image, '--name', name)
                run(*k, 'wait', '--for=condition=Ready', 'nodes', '--all', '--timeout=90s', timeout=100)
                run(*k, 'create', '-f', '-', stdin=json.dumps(ns))
                # Synthetic, one-run data. Never serialize it to an artifact or pass it on the command line.
                fixture = {'apiVersion': 'v1', 'kind': 'Secret', 'metadata': {'name': 'fixture'},
                           'immutable': True, 'stringData': {'token': secrets.token_hex(32)}}
                subprocess.run([*k, 'create', '-f', '-'], input=json.dumps(fixture), text=True,
                               capture_output=True, check=True, timeout=30)
                for obj in objects:
                    run(*k, 'create', '-f', '-', stdin=json.dumps(obj))
                run(*k, 'wait', '--for=condition=Ready', 'pod/server', 'pod/probe', '--timeout=75s', timeout=85)
                verify_http(k, name, revision)
                if args.ci:
                    interactive(k, 0)
                else:
                    age, _ = sample(k, name)
                    interactive(k, max(1, int(ttl - age - 5)))
                elapsed, stats = sample(k, name)
                result = report(name, revision, elapsed, stats, price)
                if args.test_deadline:
                    run(*k, 'wait', '--for=jsonpath={.status.reason}=DeadlineExceeded',
                        'pod/server', '--timeout=115s', timeout=125)
                    result += '\n\nKubernetes enforced the 90-second deadline.'
            result += '\n\nCluster removal verified.\n'
            print(result)
            if args.ci:
                with open(os.environ['GITHUB_STEP_SUMMARY'], 'a') as summary:
                    print(result, file=summary)
        finally:
            if not args.ci:
                run('docker', 'image', 'rm', image)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--ci', action='store_true')
    mode.add_argument('--pr')
    parser.add_argument('--minutes', type=int, choices=range(1, 61), default=15)
    parser.add_argument('--test-deadline', action='store_true')
    options = parser.parse_args()
    if options.test_deadline and not options.ci:
        parser.error('Deadline verification is for CI only')
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    preview(options)
