"""Shared learning setup for disposable database tests."""
from .web import PublicApiFixture


class LearningFixture(PublicApiFixture):
    def template(self, *, active=True, deleted=False):
        [(identifier,)] = self.sql(
            """INSERT INTO challenge_templates
               (name, description, category, difficulty, creator_id, is_active, marked_for_deletion, ready_to_launch)
               VALUES (%s, '<script>test only</script>', 'web', 'easy', %s, %s, %s, TRUE)
               RETURNING id""",
            (self.username, self.user_id, active, deleted),
        )
        flags = self.sql(
            """INSERT INTO challenge_flags (challenge_template_id, flag, description, points)
               VALUES (%s, 'not-a-public-flag', 'First discovery', 100),
                      (%s, 'another-secret-flag', 'Second discovery', 50)
               RETURNING id""",
            (identifier, identifier),
        )
        return identifier, [flag for (flag,) in flags]
