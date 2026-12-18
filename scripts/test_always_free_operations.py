"""Check infrastructure cost boundaries and backup recovery/retention behavior."""
import base64
import subprocess
import importlib.util
from pathlib import Path
import unittest
import os
import json
from unittest.mock import patch
from oci_target_fixture import TARGET
from unittest.mock import Mock


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ROOT = Path(__file__).resolve().parent.parent
backup = load('backup', ROOT / 'deploy/backup/backup.py')
guard = load('guard', ROOT / 'scripts/check-always-free-plan.py')


PAYLOAD = guard.OKE_BOOTSTRAP + guard.INSTALLER.read_bytes() + b'\n'
METADATA = {'areLegacyImdsEndpointsDisabled': 'true', 'user_data': base64.b64encode(PAYLOAD).decode()}


class SafetyTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {"OCI_TARGET_CONFIG_JSON": json.dumps(TARGET)})
        env.start()
        self.addCleanup(env.stop)

    def plan(self, typ, after, actions=None):
        return {'resource_changes': [{'mode': 'managed', 'address': typ + '.grocery', 'type': typ,
                                      'change': {'after': after, 'actions': actions or ['create']}}]}

    def test_paid_database_and_worker_substitution_rejected(self):
        with self.assertRaisesRegex(ValueError, 'Unapproved'):
            guard.check(self.plan('oci_psql_db_system', {}))
        node = {'node_shape': 'VM.Standard.A1.Flex', 'node_shape_config': [{'ocpus': 2, 'memory_in_gbs': 12}],
                'node_config_details': [{'size': 1}], 'node_source_details': [{'boot_volume_size_in_gbs': 50}],
                'node_metadata': METADATA}
        guard.check(self.plan('oci_containerengine_node_pool', node))
        subprocess.run(['bash', '-n'], input=PAYLOAD, check=True)
        self.assertIn(b'OnCalendar=*-*-* 05:35:00 America/New_York', PAYLOAD)
        for data in (b'', guard.OKE_BOOTSTRAP, PAYLOAD.replace(b'opc/v2', b'opc/v1')):
            bad = dict(METADATA, user_data=base64.b64encode(data).decode())
            with self.assertRaisesRegex(ValueError, 'OKE bootstrap'):
                guard.check(self.plan('oci_containerengine_node_pool', dict(node, node_metadata=bad)))
        # OCI's real plan schema reports boot volume GB as a string.
        node['node_source_details'][0]['boot_volume_size_in_gbs'] = '50'
        guard.check(self.plan('oci_containerengine_node_pool', node))
        node['node_source_details'][0]['boot_volume_size_in_gbs'] = '100'
        with self.assertRaisesRegex(ValueError, 'envelope'):
            guard.check(self.plan('oci_containerengine_node_pool', node))
        node['node_source_details'][0]['boot_volume_size_in_gbs'] = '50'
        for field, value in [('node_shape', 'VM.Standard.E5.Flex'), ('node_metadata', {})]:
            with self.assertRaises(ValueError):
                guard.check(self.plan('oci_containerengine_node_pool', dict(node, **{field: value})))
        node['node_config_details'][0]['size'] = 2
        with self.assertRaisesRegex(ValueError, 'envelope'):
            guard.check(self.plan('oci_containerengine_node_pool', node))

    def test_capacity_retry_rejects_changes_to_existing_platform(self):
        for typ, action in [('oci_core_vcn', 'create'), ('oci_core_vcn', 'update'),
                            ('oci_containerengine_cluster', 'update'), ('random_password', 'create')]:
            with self.assertRaisesRegex(ValueError, 'retry forbids'):
                guard.check(self.plan(typ, {}, [action]), nodepool_retry_only=True)
        node = {'node_shape': 'VM.Standard.A1.Flex', 'node_shape_config': [{'ocpus': 2, 'memory_in_gbs': 12}],
                'node_config_details': [{'size': 1}], 'node_source_details': [{'boot_volume_size_in_gbs': '50'}],
                'node_metadata': METADATA}
        plan = self.plan('oci_containerengine_node_pool', node)
        plan['resource_changes'][0]['address'] = 'oci_containerengine_node_pool.grocery'
        guard.check(plan, nodepool_retry_only=True)
        plan['resource_changes'][0]['change']['actions'] = ['update']
        with self.assertRaisesRegex(ValueError, 'retry forbids'):
            guard.check(plan, nodepool_retry_only=True)

    def test_controller_owns_load_balancer(self):
        foundation = ROOT / 'infra/cluster-foundation'
        migration = (foundation / 'load-balancer-name.tf').read_text()
        self.assertIn('from = terraform_data.caddy_load_balancer_name', migration)
        self.assertRegex(migration, r'destroy\s*=\s*false')
        for path in foundation.glob('*.tf'):
            self.assertNotRegex(path.read_text(), r'oci\s+lb\s+load-balancer\s+(update|delete)')

    def test_wrong_compartment_and_replacement_rejected(self):
        with self.assertRaisesRegex(ValueError, 'another tenancy'):
            guard.check(self.plan('oci_core_vcn', {'compartment_id': 'other-compartment'}))
        with self.assertRaisesRegex(ValueError, 'replacement'):
            guard.check(self.plan('oci_core_vcn', {}, ['delete', 'create']))

    def test_backup_keeps_five_and_ignores_partial_archives(self):
        client = Mock()
        names = ['postgres/2020010' + str(day) + 'T090000Z-' + 'a' * 32 + '.json' for day in range(1, 8)]
        backup.prune(client, 'namespace', 'bucket', names[::-1] + ['postgres/partial.dump.age', 'unrelated.json'])
        self.assertEqual(client.delete_object.call_count, 4)
        self.assertEqual(client.delete_object.call_args_list[0].args[2], names[0])
        self.assertEqual(client.delete_object.call_args_list[1].args[2], names[0][:-5] + '.dump.age')

    def test_retention_stops_on_failed_marker_deletion(self):
        client = Mock()
        client.delete_object.side_effect = RuntimeError('simulated denied deletion')
        names = ['postgres/2020010' + str(day) + 'T090000Z-' + 'a' * 32 + '.json' for day in range(1, 7)]
        with self.assertRaises(RuntimeError):
            backup.prune(client, 'namespace', 'bucket', names)
        self.assertEqual(client.delete_object.call_count, 1)

    def test_backup_requires_explicit_approved_bucket(self):
        approved = {'OCI_NAMESPACE': 'example', 'EXPECTED_OCI_NAMESPACE': 'example',
                    'BACKUP_BUCKET': 'example-backups', 'EXPECTED_BACKUP_BUCKET': 'example-backups'}
        self.assertEqual(backup.backup_target(approved), ('example', 'example-backups'))
        for change in [{'BACKUP_BUCKET': 'other'}, {'OCI_NAMESPACE': 'other'}, {'EXPECTED_BACKUP_BUCKET': ''}]:
            with self.assertRaises(ValueError):
                backup.backup_target(approved | change)

    def test_backup_refuses_plaintext_or_wrong_database_endpoint(self):
        for url in ['postgresql://backup:password@public.example/postgres?sslmode=verify-full',
                    'postgresql://backup:password@postgres.grocery.svc.cluster.local/postgres?sslmode=disable']:
            with self.assertRaises(ValueError):
                backup.database_env(url)
        env = backup.database_env('postgresql://grocery_backup:p%40ss@postgres.grocery.svc.cluster.local/postgres?sslmode=verify-full')
        self.assertEqual(env['PGPASSWORD'], 'p@ss')
        self.assertEqual(env['PGSSLMODE'], 'verify-full')


if __name__ == '__main__':
    unittest.main()
