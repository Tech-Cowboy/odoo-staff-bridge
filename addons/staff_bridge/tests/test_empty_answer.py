from unittest.mock import patch

import requests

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

    def test_a_web_page(self):
        """The address of the login page, or of another website. Settings and queue say that instead of an error nobody understands."""
        bridge = self.env["staff.bridge.enterprise"]
        answer = requests.Response()
        with patch.object(requests, "post", lambda *_args, **_more: answer):
            page = "Enterprise did not answer (a web page came instead). Check the address, such as https://mycompany.odoo.com, and the database name."
            for status, reason, text, expected in (
                (200, "OK", "<!DOCTYPE html><title>Log in</title>", page),
                (404, "Not Found", "<!doctype html>Not Found", page),
                (502, "Bad Gateway", "<html>", "Enterprise said 502: Bad Gateway"),
                (403, "Forbidden", '{"message": "You may not"}', 'Enterprise said 403: {"message": "You may not"}'),
            ):
                answer.status_code, answer.reason, answer._content = status, reason, text.encode()
                with self.subTest(status), self.assertRaises(EnterpriseError) as caught:
                    bridge.staff_count()
                self.assertEqual((str(caught.exception), caught.exception.status), (expected, None if expected == page else status))
            answer.status_code, answer._content = 200, b"3"
            self.assertEqual(bridge.staff_count(), 3)
