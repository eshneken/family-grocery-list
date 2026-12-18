import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import security_updates as updates
import image_updates as images


class SecurityUpdates(unittest.TestCase):
    def test_stable_same_major_no_downgrade(self):
        releases = [{'version': v} for v in ('v24.0.0', 'v22.9.0', 'v22.10.0', 'v22.11.0-rc.1')]
        self.assertEqual(updates.latest('22.8.0', releases), '22.10.0')
        self.assertEqual(updates.latest('22.11.0', releases), '22.11.0')
        with self.assertRaises(ValueError):
            updates.latest('20.0.0', releases)

    def test_image_must_support_both_platforms(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.addCleanup(os.chdir, os.getcwd())
            os.chdir(tmp)
            pin, docker = Path('.node-version'), Path('Dockerfile')
            pin.write_text('22.9.0\n')
            docker.write_text('FROM node:22.9.0-alpine AS base\n')
            releases = [{'version': 'v22.10.0'}]
            tag = {'images': [{'os': 'linux', 'architecture': 'amd64'}]}
            with patch.object(updates, 'fetch', side_effect=[releases, tag]):
                with self.assertRaises(ValueError):
                    updates.update_node()
            self.assertEqual(pin.read_text().strip(), '22.9.0')
            tag['images'].append({'os': 'linux', 'architecture': 'arm64'})
            with patch.object(updates, 'fetch', side_effect=[releases, tag]):
                updates.update_node()
            self.assertEqual(pin.read_text().strip(), '22.10.0')
            self.assertIn('node:22.10.0-', docker.read_text())

    def test_lockfile_must_reduce_findings_without_raising_severity(self):
        counts = dict(critical=0, high=1, moderate=2, low=0, total=3)
        self.assertFalse(updates.improved(counts, counts))
        self.assertFalse(updates.improved(counts, dict(counts, critical=1, moderate=0, total=2)))
        self.assertTrue(updates.improved(counts, dict(counts, high=0, total=2)))

    def test_ci_pin_matches_docker(self):
        self.assertIn(f'FROM node:{Path(".node-version").read_text().strip()}-alpine AS base',
                      Path('Dockerfile').read_text().splitlines())



class StackSecurity(unittest.TestCase):
    def test_duplicate_packages_count_once_per_advisory(self):
        from stack_security import summarize
        vuln = dict(VulnerabilityID='example', Severity='HIGH', FixedVersion='1.0')
        self.assertEqual(summarize([{'Vulnerabilities': [vuln, vuln],
                                     'Misconfigurations': [{'Severity': 'CRITICAL'}]}]),
                         (0, 1, 1, 1))

    def test_skip_backup_only_build(self):
        from stack_security import deployed_release
        runs = [{'databaseId': 2, 'headSha': 'backup'}, {'databaseId': 1, 'headSha': 'app'}]
        job = {'name': 'Apply schema changes and deploy production', 'conclusion': 'success'}
        with patch('stack_security.gh', side_effect=[runs, {'jobs': []}, {'jobs': [job]}]):
            self.assertEqual(deployed_release(), 'app')

    def test_no_deployment_fails(self):
        from stack_security import deployed_release
        with patch('stack_security.gh', return_value=[]):
            with self.assertRaises(RuntimeError):
                deployed_release()


class ImageUpdates(unittest.TestCase):
    def test_version_limits(self):
        rows = [dict(Type='gobinary', Vulnerabilities=[
            dict(PkgName='stdlib', Severity='HIGH', FixedVersion='1.28.0, 1.27.6'),
            dict(PkgName='github.com/caddyserver/caddy/v2', InstalledVersion='v2.11.9',
                 Severity='CRITICAL', FixedVersion='v3.0.0, v2.11.10')])]
        source = 'FROM golang:1.27.5-alpine\nRUN go get github.com/caddyserver/caddy/v2/cmd/caddy@v2.11.9'
        self.assertEqual(images.refresh('caddy', source, rows),
                         source.replace('1.27.5', '1.27.6').replace('2.11.9', '2.11.10'))

    def test_clean_images_skip_build(self):
        with patch.object(images, 'checked_results', return_value=[]), patch('subprocess.run') as run:
            for name in images.COMPONENTS:
                self.assertTrue(images.propose(name, Path(), Path()))
            run.assert_not_called()

    def test_only_publish_improvements_and_verify_remote_before_pinning(self):
        row = dict(Type='alpine', Vulnerabilities=[
            dict(PkgName='busybox', Severity='HIGH', VulnerabilityID='CVE-1')])
        original = images.PLATFORM.read_bytes()
        with tempfile.TemporaryDirectory() as tmp:
            self.addCleanup(os.chdir, os.getcwd())
            os.chdir(tmp)
            images.PLATFORM.parent.mkdir(parents=True)
            images.PLATFORM.write_bytes(original)
            path = Path('deploy/caddy/Dockerfile')
            path.parent.mkdir(parents=True)
            path.write_text('original')
            pin = 'sha256:' + 'a' * 64
            with patch.dict(os.environ, GITHUB_REPOSITORY='org/repo', GITHUB_RUN_ID='1',
                            GITHUB_RUN_ATTEMPT='1', GITHUB_STEP_SUMMARY='summary'), \
                    patch.object(images, 'checked_results', return_value=[row]), \
                    patch.object(images, 'refresh', return_value='candidate'), \
                    patch.object(images, 'digest', return_value=pin), \
                    patch('subprocess.run') as run, patch.object(images, 'scan_candidate') as scan:
                new = {('CVE-2', 'other', 'CRITICAL')}
                for scan_results in ([new], [images.serious([row])], [set(), new]):
                    scan.side_effect = scan_results
                    with self.assertRaises(ValueError):
                        images.propose('caddy', Path(), Path())
                    if len(scan_results) == 1:
                        self.assertFalse(any('push' in c.args[0] for c in run.call_args_list))
                    self.assertEqual(path.read_text(), 'original')
                    self.assertEqual(images.PLATFORM.read_bytes(), original)
                scan.side_effect = [set(), set()]
                self.assertTrue(images.propose('caddy', Path(), Path()))
                self.assertEqual(images.image('caddy'), 'ghcr.io/org/repo@' + pin)


if __name__ == '__main__':
    unittest.main()
