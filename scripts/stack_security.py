"""Scan the last successful release and infrastructure pins without cluster credentials."""
import json
import os
from pathlib import Path
import re
import subprocess


def gh(*args):
    return json.loads(subprocess.check_output(['gh', *args]))


def deployed_release():
    runs = gh('run', 'list', '--workflow', 'application.yml', '--branch', 'master',
              '--status', 'success', '--limit', '30', '--json', 'databaseId,headSha')
    for run in runs:
        jobs = gh('run', 'view', str(run['databaseId']), '--json', 'jobs')['jobs']
        if any(job['name'] == 'Apply schema changes and deploy production'
               and job['conclusion'] == 'success' for job in jobs):
            return run['headSha']
    raise RuntimeError('No successful application deployment found')


def image(name):
    if name == 'app':
        return 'ghcr.io/' + os.environ['GITHUB_REPOSITORY'].lower() + ':' + deployed_release()
    if name == 'backup':
        ref = os.environ['BACKUP_IMAGE']
        if not re.fullmatch(r'ghcr.io/[a-z0-9._/-]+@sha256:[0-9a-f]{64}', ref):
            raise ValueError('Expected the pinned OCI_BACKUP_IMAGE')
        return ref
    text = Path('infra/cluster-foundation/variables.tf').read_text()
    block = text.split(f'variable "{name}_image" {{', 1)[1].split('\n}', 1)[0]
    ref, = re.findall(r'ghcr.io/[a-z0-9._/-]+@sha256:[0-9a-f]{64}', block)
    return ref


def scan(name, folder):
    if name == 'source':
        command = ['fs', '--scanners', 'vuln,misconfig', '--include-dev-deps', '.']
    else:
        command = ['image', '--image-src', 'remote', '--platform', 'linux/arm64',
                   '--scanners', 'vuln', image(name)]
    output = folder / (name + '.json')
    subprocess.run(['trivy', *command[:-1], '--quiet', '--timeout', '8m',
                    '--format', 'json', '--output', str(output), command[-1]], check=True)
    results = json.loads(output.read_text())['Results']
    kinds = {row['Type'] for row in results}
    required = {'source': {'terraform', 'kubernetes', 'dockerfile', 'npm'},
                'app': {'node-pkg'}, 'backup': {'python-pkg'}, 'caddy': {'gobinary'}}
    if not results or not required.get(name, set()) <= kinds:
        raise ValueError(f'Incomplete {name} scan')
    return results


def summarize(results):
    issues = [v for row in results for v in row.get('Vulnerabilities', [])]
    serious = [v for v in issues if v['Severity'] in ('HIGH', 'CRITICAL')]
    configs = [m for row in results for m in row.get('Misconfigurations', [])
               if m['Severity'] in ('HIGH', 'CRITICAL')]
    return (len({v['VulnerabilityID'] for v in serious if v['Severity'] == 'CRITICAL'}),
            len({v['VulnerabilityID'] for v in serious if v['Severity'] == 'HIGH'}),
            len({v['VulnerabilityID'] for v in serious if v.get('FixedVersion')}),
            len(configs))


def main():
    folder = Path(os.environ['RUNNER_TEMP']) / 'security-reports'
    folder.mkdir(exist_ok=True)
    failed = []
    with open(os.environ['GITHUB_STEP_SUMMARY'], 'a') as summary:
        print('### ARM64 release images and source configuration', file=summary)
        print('| Component | Critical IDs | High IDs | High/critical IDs with fix | High/critical configuration findings |', file=summary)
        print('|---|---:|---:|---:|---:|', file=summary)
        for name in ('source', 'app', 'caddy', 'postgres', 'backup'):
            try:
                counts = summarize(scan(name, folder))
                print('', name, *counts, '', sep=' | ', file=summary)
                if any(counts):
                    print(f'::warning::{name} has findings. Review the security report artifact.')
            except Exception as exc:
                print(f'::error::{name} scan failed: {type(exc).__name__}')
                failed.append(name)
        print('\nFindings are advisory. See the JSON artifacts for all severities and package paths.', file=summary)
    if failed:
        raise SystemExit('Incomplete checks: ' + ', '.join(failed))


if __name__ == '__main__':
    main()
