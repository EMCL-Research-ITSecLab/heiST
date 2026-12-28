"""Shared challenge setup for disposable database tests."""
from unittest.mock import Mock
from .learning import LearningFixture


class ChallengeFixture(LearningFixture):
    def setUp(self):
        super().setUp()
        self.platform = Mock()
        self.app.extensions['internal_client_factory'] = lambda: self.platform
        self.identifier, self.flags = self.template()
        self.sql('UPDATE challenge_templates SET solution=%s WHERE id=%s', ('private-tutor-solution', self.identifier))

    def instance(self):
        identifier = self.sql("INSERT INTO challenges(challenge_template_id,subnet,lifecycle_state,pre_assigned_user_id,expires_at) VALUES (%s,NULL,'ACTIVE',%s,CURRENT_TIMESTAMP+INTERVAL '30 minutes') RETURNING id", (self.identifier, self.user_id))[0][0]
        self.sql('UPDATE users SET running_challenge=%s WHERE id=%s', (identifier, self.user_id))
        return identifier

    def action(self, action, **values):
        return self.request('challenge', 'POST', json={'action': action, 'challenge_id': self.identifier, **values})
