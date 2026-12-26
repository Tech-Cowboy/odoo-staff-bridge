from unittest.mock import patch

from odoo.tests import TransactionCase, tagged

from ..models.enterprise import EnterpriseError


@tagged("at_install", "-post_install")
class TestEmptyAnswer(TransactionCase):
    """If the bridge user in Enterprise loses its rights, the answer can be an empty list. That must not archive everybody."""

    def test_nobody_is_archived(self):
        bridge = self.registry["staff.bridge.enterprise"]
        self.env["hr.employee"].with_context(from_bridge=True).create({"name": "Lena Marsh", "bridge_contact": 7})
        jobs = self.env["staff.bridge.job"]
        jobs.search([]).unlink()
        with patch.object(bridge, "_call", lambda *args, **values: []), self.assertRaises(EnterpriseError):
            jobs._compare()
        self.assertFalse(jobs.search([]))
