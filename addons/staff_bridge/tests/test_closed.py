from unittest.mock import patch

from odoo.exceptions import AccessError
from odoo.modules.neutralize import get_neutralization_queries
from odoo.tests import HttpCase, new_test_user, tagged


@tagged("post_install", "-at_install")
class TestClosed(HttpCase):
    """The bridge works with the key of a user in Enterprise. Nobody may borrow that key by calling its methods from a browser or over the API."""

    def test_nobody_borrows_the_key(self):
        asked = []
        self.startPatcher(patch.object(self.registry["staff.bridge.enterprise"], "_call", lambda _self, method, **values: asked.append(method) or []))
        for login, groups in (("customer", "base.group_portal"), ("employee", "base.group_user"), ("administrator", "base.group_system")):
            new_test_user(self.env, login, groups)
            self.authenticate(login, login)
            for method, args in (("staff_count", []), ("contacts", [[]]), ("write_back", [7, {"work_email": "somebody@else.example"}])):
                with self.subTest(login=login, method=method):
                    call = {"model": "staff.bridge.enterprise", "method": method, "args": [[], *args], "kwargs": {}}
                    answer = self.url_open("/web/dataset/call_kw", json={"jsonrpc": "2.0", "method": "call", "params": call}).json()
                    self.assertEqual(answer.get("error", {}).get("data", {}).get("name"), "odoo.exceptions.AccessError", answer)
        self.assertFalse(asked, "Enterprise was asked")

    def test_nobody_chooses_the_contact(self):
        """Whoever changes an employee changes the contact in Enterprise whose number stands there."""
        people = self.env["hr.employee"].with_user(new_test_user(self.env, "officer", "hr.group_hr_user"))
        lena = people.create({"name": "Lena Marsh"})
        for wrong in (lambda: lena.write({"bridge_contact": 7}), lambda: people.create({"name": "Lena Marsh", "bridge_contact": 7}),
                      lambda: people.with_context(default_bridge_contact=7).create({"name": "Lena Marsh"})):
            self.assertRaises(AccessError, wrong)
        lena.job_title = "Cashier"
        self.assertEqual((lena.job_title, lena.bridge_contact), ("Cashier", 0))

    def test_a_neutralized_copy_has_no_key(self):
        params = self.env["ir.config_parameter"]
        for name in ("url", "key", "secret"):
            params.set_str(f"staff_bridge.{name}", "test")
        self.env.flush_all()
        for query in get_neutralization_queries(["staff_bridge"]):  # what Odoo runs in a copy
            self.env.cr.execute(query)
        self.env.cr.execute("SELECT key FROM ir_config_parameter WHERE key IN ('staff_bridge.url', 'staff_bridge.key', 'staff_bridge.secret')")
        self.assertEqual(self.env.cr.fetchall(), [("staff_bridge.url",)])
