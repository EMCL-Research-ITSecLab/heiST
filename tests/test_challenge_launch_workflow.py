"""Exercise the launch workflow and confine rollback to its own assignment."""
from contextlib import nullcontext
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from heist.platform.challenges import launch, stop
from heist.platform.challenges.ownership import assign_instance, take_ready_instance
from heist.platform.models import Challenge, ChallengeTemplate
from tests.fixtures.instance import InstanceFixture
from tests.fixtures.postgres import requires_postgres


class LaunchFixture:
    def setUp(self):
        super().setUp()
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.database = object()
        self.challenge = Challenge(challenge_id=101, template=ChallengeTemplate(7), subnet='10.128.0.0/28')
        self.challenge.networks = dict(enumerate([
            SimpleNamespace(subnet='10.128.0.8/29', accessible=True),
            SimpleNamespace(subnet='10.128.0.0/29', accessible=True),
            SimpleNamespace(subnet='10.128.9.0/24', accessible=False),
        ]))
        settings = {'DNSMASQ_INSTANCES_DIR': str(self.directory / 'dnsmasq'),
                    'db_connection_context': lambda: nullcontext(self.database),
                    'template_guard': lambda *args, **kwargs: nullcontext(),
                    'require_available_template': Mock(),
                    'acquire_exclusive_launch_lock': Mock(return_value=object()),
                    'release_exclusive_launch_lock': Mock(),
                    'launch_timing_logger': Mock(),
                    'fetch_user_vpn_ip': Mock(return_value='10.64.0.10'),
                    'fetch_user_email': Mock(return_value='fixture@example.invalid'),
                    'fetch_user_unique_id': Mock(return_value='fixture-user'),
                    'fetch_challenge_flags': Mock(),
                    'get_ready_challenge': Mock(return_value=self.challenge),
                    'try_attach_to_running_warmup': Mock(return_value=None),
                    'check_running_warmup': Mock(return_value=None),
                    'warmup_challenge': Mock(return_value=self.challenge),
                    'add_running_challenge_to_user': Mock(),
                    'fetch_machines': Mock(),
                    'fetch_networks_and_connections': Mock(),
                    'start_dnsmasq_instances': Mock(return_value=['fixture-route']),
                    'force_dhcp_renew_on_windows_machines': Mock(),
                    'renew_linux_entrypoints': Mock(),
                    'process_all_user_specific_flags': Mock(),
                    'add_iptables_rules': Mock(),
                    'finalize_launch': Mock(),
                    'stop_challenge': Mock()}
        self.steps = SimpleNamespace(**settings)
        self.enterContext(patch.multiple(launch, **settings))

    def start_challenge(self):
        return launch.launch_challenge(7, 2, 'fixture-vpn-monitor', 'fixture-dmz-monitor')

    def assert_lock_released(self):
        self.steps.release_exclusive_launch_lock.assert_called_once_with(
            2, self.steps.acquire_exclusive_launch_lock.return_value,
        )


class ChallengeLaunchWorkflowTests(LaunchFixture, unittest.TestCase):
    def test_waits_for_an_eligible_warmup_and_activates_after_setup(self):
        self.steps.get_ready_challenge.side_effect = [None, None, self.challenge]
        self.steps.try_attach_to_running_warmup.return_value = 101
        self.steps.check_running_warmup.return_value = 101
        effects = Mock()
        effects.attach_mock(self.steps.add_running_challenge_to_user, 'assign')
        effects.attach_mock(self.steps.renew_linux_entrypoints, 'renew')
        effects.attach_mock(self.steps.add_iptables_rules, 'firewall')
        effects.attach_mock(self.steps.finalize_launch, 'activate')
        with patch.object(launch.time, 'sleep'):
            self.assertEqual(self.start_challenge(), ['10.128.0.0/29', '10.128.0.8/29'])
        self.assertEqual([call[0] for call in effects.mock_calls], ['assign', 'renew', 'firewall', 'activate'])
        self.steps.renew_linux_entrypoints.assert_called_once_with(self.challenge, '10.64.0.10', ['fixture-route'])
        self.steps.check_running_warmup.assert_called_with(7, 2, self.database)
        self.steps.warmup_challenge.assert_not_called()
        self.assert_lock_released()

    def test_falls_back_to_cold_start_if_the_warmup_disappears(self):
        self.steps.get_ready_challenge.return_value = None
        self.steps.try_attach_to_running_warmup.return_value = 101
        self.start_challenge()
        self.steps.warmup_challenge.assert_called_once_with(2, 7, 'fixture-vpn-monitor', 'fixture-dmz-monitor')
        self.steps.finalize_launch.assert_called_once_with(self.database, 101, 2)
        self.assert_lock_released()

    def test_unknown_preparation_outcome_cannot_stop_an_existing_instance(self):
        self.steps.get_ready_challenge.side_effect = RuntimeError('reservation not confirmed')
        with self.assertRaisesRegex(ValueError, 'reservation not confirmed'):
            self.start_challenge()
        self.steps.stop_challenge.assert_not_called()
        self.steps.finalize_launch.assert_not_called()
        self.assert_lock_released()

    def test_assignment_failure_rolls_back_only_the_selected_instance(self):
        self.steps.add_running_challenge_to_user.side_effect = RuntimeError('different active instance')
        with self.assertRaisesRegex(ValueError, 'different active instance'):
            self.start_challenge()
        self.steps.stop_challenge.assert_called_once_with(2, expected_challenge_id=101)
        self.steps.finalize_launch.assert_not_called()
        self.assert_lock_released()

    def test_network_failure_is_preserved_when_compensation_also_fails(self):
        self.steps.renew_linux_entrypoints.side_effect = RuntimeError('lease unavailable')
        self.steps.stop_challenge.side_effect = RuntimeError('compensation unavailable')
        with self.assertRaisesRegex(ValueError, 'lease unavailable'):
            self.start_challenge()
        self.steps.stop_challenge.assert_called_once_with(2, expected_challenge_id=101)
        self.steps.finalize_launch.assert_not_called()
        self.assert_lock_released()

    def test_database_fetch_failure_releases_the_lock_without_compensating(self):
        self.steps.fetch_user_email.side_effect = RuntimeError('database unavailable')
        with self.assertRaisesRegex(ValueError, 'fetching from database'):
            self.start_challenge()
        self.steps.get_ready_challenge.assert_not_called()
        self.steps.stop_challenge.assert_not_called()
        self.assert_lock_released()

    def test_lock_release_failure_does_not_change_successful_activation(self):
        self.steps.release_exclusive_launch_lock.side_effect = OSError('fixture lock error')
        self.assertEqual(self.start_challenge(), ['10.128.0.0/29', '10.128.0.8/29'])
        self.steps.finalize_launch.assert_called_once_with(self.database, 101, 2)


@requires_postgres
class LaunchCompensationTests(InstanceFixture, unittest.TestCase):
    def test_failed_assignment_to_another_template_preserves_the_active_student(self):
        self.sql('UPDATE users SET running_challenge=%s WHERE id=%s', (self.instance, self.user_id))
        candidate_template = self.sql(
            "INSERT INTO challenge_templates(name,category,difficulty,creator_id) VALUES (%s,'web','easy',%s) RETURNING id",
            ('candidate ' + self.username, self.user_id),
        )[0][0]
        candidate = self.sql(
            "INSERT INTO challenges(challenge_template_id,subnet,lifecycle_state) VALUES (%s,NULL,'READY') RETURNING id",
            (candidate_template,),
        )[0][0]
        postgres = self.psycopg2.connect(**self.settings)
        self.addCleanup(postgres.close)
        postgres.autocommit = True
        selected = take_ready_instance(postgres, candidate_template, self.user_id)[0]
        self.assertEqual(selected, candidate)
        with self.assertRaisesRegex(RuntimeError, 'could not be assigned exclusively'):
            assign_instance(postgres, candidate, self.user_id)

        from contextlib import closing
        with (
            patch.object(stop, 'db_connection_context',
                         side_effect=lambda: closing(self.psycopg2.connect(**self.settings))),
            patch.object(stop, 'remove_user_iptables_rules') as firewall,
        ):
            launch._stop_failed_launch(SimpleNamespace(id=candidate), self.user_id)
        firewall.assert_not_called()
        self.assertEqual(self.sql('SELECT running_challenge FROM users WHERE id=%s', (self.user_id,)),
                         [(self.instance,)])
        self.assertEqual(self.sql('SELECT lifecycle_state FROM challenges WHERE id=%s', (self.instance,)),
                         [('ACTIVE',)])
