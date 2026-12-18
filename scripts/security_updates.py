"""Prepare a same-major Node update and compatible npm security fixes."""
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from urllib.request import urlopen


def fetch(url):
    with urlopen(url, timeout=30) as response:
        return json.load(response)


def version(value):
    if not re.fullmatch(r'\d+\.\d+\.\d+', value):
        raise ValueError('Expected a stable Node version')
    return tuple(map(int, value.split('.')))


def latest(current, releases):
    major = version(current)[0]
    candidates = [r['version'][1:] for r in releases
                  if re.fullmatch(rf'v{major}\.\d+\.\d+', r['version'])]
    return max([current, max(candidates, key=version)], key=version)


def update_node():
    pin = Path('.node-version')
    docker = Path('Dockerfile')
    current = pin.read_text().strip()
    target = latest(current, fetch('https://nodejs.org/dist/index.json'))
    line = f'FROM node:{current}-bookworm-slim AS base'
    contents = docker.read_text()
    if contents.splitlines().count(line) != 1:
        raise ValueError('Dockerfile and .node-version must agree')
    print(f'Node.js {current} → {target}')
    if target == current:
        return
    tag = fetch(f'https://hub.docker.com/v2/repositories/library/node/tags/{target}-bookworm-slim')
    arches = {i['architecture'] for i in tag['images'] if i['os'] == 'linux'}
    if not {'arm64', 'amd64'} <= arches:
        raise ValueError('Waiting for both Linux image architectures')
    docker.write_text(contents.replace(line, line.replace(current, target)))
    pin.write_text(target + '\n')


def audit(folder):
    result = subprocess.run(['npm', 'audit', '--json', '--audit-level=low'],
                            cwd=folder, stdout=subprocess.PIPE, text=True)
    data = json.loads(result.stdout)
    counts = data['metadata']['vulnerabilities']
    if 'error' in data or result.returncode != int(counts['total'] > 0):
        raise RuntimeError('Unexpected npm audit result')
    print('npm audit:', counts)
    return counts


def improved(before, after):
    return after['total'] < before['total'] and all(
        after[key] <= before[key] for key in ('critical', 'high', 'moderate', 'low'))


def update_npm():
    # Isolate npm from developer node_modules and never execute lifecycle scripts.
    with tempfile.TemporaryDirectory() as tmp:
        for name in ('package.json', 'package-lock.json'):
            shutil.copy(name, tmp)
        before = audit(tmp)
        if not before['total']:
            return 0
        result = subprocess.run(['npm', 'audit', 'fix', '--package-lock-only',
                                 '--ignore-scripts', '--no-fund'], cwd=tmp)
        if result.returncode not in (0, 1):
            result.check_returncode()
        after = audit(tmp)
        if not improved(before, after):
            print('No compatible improvement. Manual review required.')
            return before['total']
        subprocess.run(['npm', 'ci', '--dry-run', '--ignore-scripts', '--no-audit',
                        '--no-fund'], cwd=tmp, check=True, stdout=subprocess.DEVNULL)
        shutil.copyfile(Path(tmp) / 'package-lock.json', 'package-lock.json')
        return after['total']


if __name__ == '__main__':
    import os
    failed = False
    for check in (update_node, update_npm):
        try:
            if check():
                failed = True
        except Exception as exc:
            print(f'{check.__name__} failed: {exc}')
            failed = True
    if 'GITHUB_OUTPUT' in os.environ:
        with open(os.environ['GITHUB_OUTPUT'], 'a') as output:
            print(f'needs_review={str(failed).lower()}', file=output)
    elif failed:
        raise SystemExit(1)
