from unittest.mock import patch

from odoo.tests import TransactionCase, tagged


@tagged("at_install", "-post_install")  # before other modules add their own work to the comparison
class TestLogin(TransactionCase):
    """A stand-in for Enterprise with one contact, no network."""

    def setUp(self):
        super().setUp()
        self.there = {"name": "Lena Marsh", "work_email": "lena@example.com", "work_phone": "555 0100", "job_title": "Cashier"}
        bridge = self.registry["staff.bridge.enterprise"]
        self.startPatcher(patch.object(bridge, "contacts", lambda *args: [{"contact": 7, "on_staff": True, "values": dict(self.there)}]))
        self.startPatcher(patch.object(bridge, "write_back", lambda _self, contact, values: self.there.update(values)))
        self.env["hr.employee"].search([("bridge_contact", ">", 0)]).with_context(from_bridge=True).bridge_contact = 0
        self.jobs = self.env["staff.bridge.job"]
        self.jobs.search([]).unlink()
        self.jobs._add("in", 7)
        self.run_queue()
        self.lena = self.env["hr.employee"].search([("bridge_contact", "=", 7)])

    def run_queue(self):
        for job in self.jobs.search([("state", "=", "waiting")], order="id"):
            job._run()
            self.assertEqual(job.state, "done", job.result)

    def login(self, **values):
        return self.env["res.users"].create({"name": "Lena Marsh", "login": "lena", **values})

    def test_login_without_email_and_phone(self):
        self.lena.user_id = self.login()
        self.assertEqual((self.lena.work_email, self.lena.work_phone), ("lena@example.com", "555 0100"))
        self.assertEqual(self.jobs._compare(), 0)

    def test_login_made_from_the_employee(self):
        self.login(create_employee_id=self.lena.id)
        self.assertEqual((self.lena.work_email, self.lena.work_phone), ("lena@example.com", "555 0100"))

    def test_login_with_another_email_settles(self):
        self.lena.user_id = self.login(email="lena.marsh@example.com")
        self.assertEqual((self.lena.work_email, self.lena.work_phone), ("lena.marsh@example.com", "555 0100"))
        self.jobs._compare()
        self.run_queue()
        self.assertEqual(self.there["work_email"], "lena.marsh@example.com")
        self.assertEqual(self.jobs._compare(), 0)

    def test_a_missed_change_there_still_comes_in(self):
        self.there["job_title"] = "Shop lead"
        self.assertEqual(self.jobs._compare(), 1)
        self.run_queue()
        self.assertEqual(self.lena.job_title, "Shop lead")
        self.assertEqual(self.jobs._compare(), 0)
