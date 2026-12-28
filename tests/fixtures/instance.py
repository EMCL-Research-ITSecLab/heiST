"""Shared instance setup for disposable database tests."""
import ipaddress
from .postgres import DatabaseFixture


class InstanceFixture(DatabaseFixture):
    def setUp(self):
        super().setUp()
        self.template = self.sql("INSERT INTO challenge_templates(name,category,difficulty,creator_id) VALUES (%s,'web','easy',%s) RETURNING id", (self.username, self.user_id))[0][0]
        self.subnet = str(ipaddress.IPv4Network((int(ipaddress.IPv4Address('10.240.0.0'))+16*self.user_id, 28)))
        self.sql('INSERT INTO challenge_subnets(subnet,available) VALUES (%s,FALSE)', (self.subnet,))
        self.instance = self.sql("INSERT INTO challenges(challenge_template_id,subnet,lifecycle_state,pre_assigned_user_id) VALUES (%s,%s,'ACTIVE',%s) RETURNING id", (self.template, self.subnet, self.user_id))[0][0]
