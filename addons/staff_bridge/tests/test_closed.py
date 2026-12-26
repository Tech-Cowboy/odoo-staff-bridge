from unittest.mock import patch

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
