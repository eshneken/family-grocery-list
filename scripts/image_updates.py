"""Build remediation proposals from trusted master only. No OCI access."""
import os
from pathlib import Path
import re
import subprocess
import sys

import security_updates
from stack_security import checked_results, image

PLATFORM = Path('infra/cluster-foundation/variables.tf')
COMPONENTS = ('caddy', 'postgres', 'backup', 'app')
DIGEST = r'sha256:[a-f0-9]{64}'


def serious(rows):
    return {(v['VulnerabilityID'], v['PkgName'], v['Severity'])
            for row in rows for v in row.get('Vulnerabilities', [])
            if v['Severity'] in ('HIGH', 'CRITICAL')}


def digest(tag):
    info = subprocess.check_output(['docker', 'buildx', 'imagetools', 'inspect', tag], text=True)
    value, = re.findall(r'^Digest:\s+(' + DIGEST + r')$', info, re.M)
    return value


def bump(text, pattern, fixed, parts):
    """Select a stable fixed release on the allowed line, never downgrade."""
    match = re.search(pattern, text)
    if not match:
        return text
    current = security_updates.version(match[1])
    versions = [security_updates.version(v) for v in re.findall(
        r'(?:^|,\s*)v?(\d+\.\d+\.\d+)(?=\s*(?:,|$))', fixed)]
    valid = [v for v in versions if v > current and v[:parts] == current[:parts]]
    if not valid:
        return text
    return text[:match.start(1)] + '.'.join(map(str, min(valid))) + text[match.end(1):]


def refresh(name, source, rows):
    if name in ('postgres', 'backup'):
        source = re.sub(r'postgres@' + DIGEST,
                        'postgres@' + digest('docker.io/library/postgres:16-alpine'), source)
    if name == 'backup':
        source = re.sub(r'python:3\.14-alpine3\.25@' + DIGEST,
                        'python:3.14-alpine3.25@' + digest('docker.io/library/python:3.14-alpine3.25'), source)
    for row in rows:
        for item in row.get('Vulnerabilities', []):
            if item['Severity'] not in ('HIGH', 'CRITICAL'):
                continue
            pkg, fixed = item['PkgName'], item.get('FixedVersion', '')
            if row['Type'] == 'gobinary':
                if pkg == 'stdlib':
                    source = bump(source, r'FROM golang:(\d+\.\d+\.\d+)-', fixed, 2)
                elif re.fullmatch(r'[a-zA-Z0-9./_-]+', pkg):
                    pattern = re.escape(pkg) + r'(?:/cmd/\w+)?@v(\d+\.\d+\.\d+)'
                    source = bump(source, pattern, fixed, 2 if item['InstalledVersion'].lstrip('v').startswith('0.') else 1)
            if name == 'backup' and row['Type'] == 'python-pkg' and pkg == 'oci':
                source = bump(source, r'oci==(\d+\.\d+\.\d+)', fixed, 1)
    return source


def smoke(name, tag):
    if name == 'postgres':
        subprocess.run(['python3', '-B', 'scripts/test_postgres_platform.py'],
                       env=dict(os.environ, POSTGRES_TEST_IMAGE=tag), check=True)
        return
    checks = {
        'caddy': 'printf "example.org {\\n reverse_proxy grocery-app:3000\\n}\\n" >/tmp/Caddyfile; caddy validate --config /tmp/Caddyfile',
        'app': 'node -v; ./node_modules/.bin/prisma -v; ./node_modules/.bin/tsx --version',
        'backup': 'pg_dump --version; pg_restore --version; age --version; /opt/backup/bin/python -c "import oci"',
    }
    subprocess.run(['docker', 'run', '--rm', '--network', 'none', '--read-only',
                    '--tmpfs', '/tmp', '--entrypoint', 'sh', tag, '-ec', checks[name]], check=True)


def scan_candidate(name, tag, folder, remote=False):
    output = folder / (name + ('-published.json' if remote else '-candidate.json'))
    subprocess.run(['trivy', 'image', '--image-src', 'remote' if remote else 'docker',
                    '--platform', 'linux/arm64', '--scanners', 'vuln', '--timeout', '8m',
                    '--format', 'json', '--output', str(output), tag], check=True)
    return serious(checked_results(name, output))


def propose(name, reports, results):
    rows = checked_results(name, reports / (name + '.json'))
    before = serious(rows)
    if not before:
        return True
    path = Path('Dockerfile') if name == 'app' else Path('deploy') / name / 'Dockerfile'
    files = [path, PLATFORM] if name != 'app' else [path, Path('.node-version'), Path('package-lock.json')]
    originals = {p: p.read_bytes() for p in files}
    accepted = False
    try:
        if name == 'app':
            security_updates.update_node()
            security_updates.update_npm()
            # A fresh base/OS rebuild alone can fix an advisory. Record that
            # request in the Dockerfile so the reviewed merge triggers deployment.
            source = re.sub(r'^LABEL org.opencontainers.image.security-refresh=.*\n', '',
                            path.read_text(), flags=re.M)
            ids = sorted({v[0] for v in before if re.fullmatch(r'[A-Za-z0-9-]+', v[0])})
            path.write_text(source.rstrip() + '\nLABEL org.opencontainers.image.security-refresh="' +
                            ','.join(ids) + '"\n')
        else:
            path.write_text(refresh(name, path.read_text(), rows))
        repo = 'ghcr.io/' + os.environ['GITHUB_REPOSITORY'].lower()
        tag = f"{repo}:security-{name}-{os.environ['GITHUB_RUN_ID']}-{os.environ['GITHUB_RUN_ATTEMPT']}"
        subprocess.run(['docker', 'build', '--pull', '--no-cache', '--platform', 'linux/arm64',
                        '-t', tag, str(path.parent)], check=True)
        smoke(name, tag)
        after = scan_candidate(name, tag, results)
        if not after < before:
            raise ValueError('No strict reduction or a new serious finding appeared')
        if name != 'app':
            subprocess.run(['docker', 'push', tag], check=True)
            pin = repo + '@' + digest(tag)
            if scan_candidate(name, pin, results, remote=True) != after:
                raise ValueError('Published scan differs from local scan')
            old = image(name)
            text = PLATFORM.read_text()
            if text.count(old) != 1:
                raise ValueError('Ambiguous Terraform pin')
            PLATFORM.write_text(text.replace(old, pin))
        if all(p.read_bytes() == data for p, data in originals.items()):
            raise ValueError('No new change to propose')
        accepted = True
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a') as summary:
            print(f'- {name} removed {len(before - after)} serious package findings, {len(after)} remaining.', file=summary)
        return not after
    finally:
        if not accepted:
            for p, data in originals.items():
                p.write_bytes(data)


def main():
    root = Path(os.environ['RUNNER_TEMP'])
    results = root / 'candidate-reports'
    results.mkdir(exist_ok=True)
    pending = []
    for name in COMPONENTS:
        try:
            if propose(name, root / 'security-reports', results):
                continue
        except Exception as error:
            print(f'::warning::{name} automatic fix unavailable ({error})')
        pending.append(name)
    if pending:
        print('::error::Manual review required for ' + ', '.join(pending))
        with open(os.environ['GITHUB_OUTPUT'], 'a') as output:
            print('pending=true', file=output)


if __name__ == '__main__':
    if sys.argv[1:] == ['--check']:
        folder = Path(os.environ['RUNNER_TEMP']) / 'security-reports'
        affected = [n for n in COMPONENTS if serious(checked_results(n, folder / (n + '.json')))]
        print('affected=' + str(bool(affected)).lower())
    else:
        main()
