"""Student read contracts run against real PostgreSQL and real session authorization."""
from contextlib import closing
import unittest

from tests.fixtures.learning import LearningFixture
from tests.fixtures.postgres import requires_postgres


@requires_postgres
class LearningViewsTests(LearningFixture, unittest.TestCase):
    def test_public_explore_hides_inactive_and_retired_exercises_without_flag_leak(self):
        visible, _ = self.template()
        hidden, _ = self.template(active=False)
        retired, _ = self.template(deleted=True)
        response = self.request('explore?search='+self.username)
        self.assertEqual(response.status_code, 200, response.json)
        data = response.json['data']
        self.assertEqual([value['id'] for value in data['challenges']], [visible])
        self.assertEqual(data['pagination']['total_items'], 1)
        self.assertNotIn('not-a-public-flag', str(data))
        self.assertNotIn('another-secret-flag', str(data))

    def test_learning_screens_require_session_and_validate_query_constraints(self):
        for endpoint in ('dashboard', 'activity', 'badges', 'announcements'):
            self.assertEqual(self.request(endpoint).status_code, 401)
        self.login()
        for endpoint in ('dashboard', 'activity', 'badges', 'announcements'):
            result = self.request(endpoint)
            self.assertEqual(result.status_code, 200, (endpoint, result.json))
            self.assertTrue(result.json['success'])
        for endpoint in ('explore?page=0','explore?sort=DROP','activity?type=unknown','announcements?importance=unknown','dashboard?data_type=unknown','dashboard?data_type=timeline&range=unknown'):
            self.assertEqual(self.request(endpoint).status_code, 400)

    def test_dashboard_does_not_count_collective_partial_flags_as_full_solves(self):
        identifier, flags = self.template()
        with closing(self.psycopg2.connect(**self.settings)) as connection:
            connection.autocommit = True
            with connection.cursor() as cursor:
                cursor.execute('SELECT id FROM api.create_user(%s,%s,%s,%s,%s)', ('other_'+self.username[4:], 'other_'+self.username+'@example.invalid', self.old_hash, self.legacy_salt, '127.0.0.1'))
                other = cursor.fetchone()[0]
                cursor.execute('INSERT INTO completed_challenges(user_id,challenge_template_id,flag_id,completed_at) VALUES (%s,%s,%s,CURRENT_TIMESTAMP),(%s,%s,%s,CURRENT_TIMESTAMP)', (self.user_id, identifier, flags[0], other, identifier, flags[1]))
        self.login()
        result = self.request('dashboard')
        self.assertEqual(result.status_code, 200, result.json)
        challenge = next(value for value in result.json['data']['challenges'] if value['id'] == identifier)
        self.assertEqual(challenge['solved_count'], 0)
        self.assertFalse(challenge['solved'])
        self.assertEqual(result.json['data']['progress']['solved'], 0)
        timeline = self.request('dashboard?data_type=timeline&range=week&view=cumulative')
        self.assertEqual(timeline.status_code, 200, timeline.json)
        self.assertEqual(len(timeline.json['data']['labels']), 7)
