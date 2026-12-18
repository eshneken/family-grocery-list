import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import security_updates as updates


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
            docker.write_text('FROM node:22.9.0-bookworm-slim AS base\n')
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
        self.assertIn(f'FROM node:{Path(".node-version").read_text().strip()}-bookworm-slim AS base',
                      Path('Dockerfile').read_text().splitlines())


if __name__ == '__main__':
    unittest.main()
