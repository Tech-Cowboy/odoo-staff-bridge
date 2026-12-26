from unittest.mock import patch

from odoo.tests import TransactionCase, new_test_user, tagged


@tagged("at_install", "-post_install")  # before other modules add their own work to the comparison
class TestLogin(TransactionCase):
    """A stand-in for Enterprise with one contact, no network."""

    def setUp(self):
        super().setUp()
        self.on_staff, self.login_there = True, False
        self.there = {"name": "Lena Marsh", "work_email": "lena@example.com", "work_phone": "555 0100", "job_title": "Cashier"}
        bridge = self.registry["staff.bridge.enterprise"]
        self.startPatcher(patch.object(bridge, "contacts", lambda *args: [{"contact": 7, "on_staff": self.on_staff, "login": self.login_there, "values": dict(self.there)}]))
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

    def change_there(self, **values):
        """Somebody saves the contact there, and the webhook tells us."""
        self.there.update(values)
        self.jobs._add("in", 7)
        self.run_queue()
        self.run_queue()  # what goes back

    def test_the_email_of_a_login_is_not_taken_over(self):
        """The link for a new password goes to it, so whoever may edit contacts in Enterprise could get into any login here."""
        user = self.login(email="lena@example.com")
        self.lena.user_id = user
        self.change_there(work_email="somebody@else.example", work_phone="555 0199")
        self.assertEqual((user.email, self.lena.work_email, self.lena.work_phone), ("lena@example.com", "lena@example.com", "555 0199"))
        self.assertEqual(self.there["work_email"], "lena@example.com", "ours goes back")
        self.assertEqual(self.jobs._compare(), 0)

        self.there["work_email"] = "somebody@else.example"  # and without a webhook
        self.assertEqual(self.jobs._compare(), 1)
        self.run_queue()
        self.run_queue()
        self.assertEqual((user.email, self.there["work_email"], self.jobs._compare()), ("lena@example.com", "lena@example.com", 0))

        user.active = False  # somebody may switch it on again
        self.change_there(work_email="somebody@else.example")
        self.assertEqual(user.email, "lena@example.com")

    def test_nor_when_somebody_comes_back(self):
        user = self.login(email="lena@example.com")
        self.lena.user_id = user
        self.on_staff = False
        self.change_there()
        self.assertFalse(self.lena.active)
        self.on_staff = True
        self.change_there(work_email="somebody@else.example", job_title="Shop lead")
        self.assertEqual((self.lena.active, self.lena.job_title, user.email, self.there["work_email"]), (True, "Shop lead", "lena@example.com", "lena@example.com"))

    def test_nor_by_a_login_without_one(self):
        self.change_there(work_email=False)
        user = self.login()
        self.lena.user_id = user
        self.change_there(work_email="somebody@else.example")
        self.assertEqual((user.email, self.lena.work_email), (False, False))
        self.assertEqual(self.there["work_email"], "somebody@else.example", "there is nothing to send back")
        self.assertEqual(self.jobs._compare(), 0)
        self.lena.work_email = "lena@example.com"
        self.run_queue()
        self.assertEqual((user.email, self.there["work_email"], self.jobs._compare()), ("lena@example.com", "lena@example.com", 0))

    def test_nor_by_a_login_that_was_taken_away(self):
        user = self.login(email="lena@example.com")
        self.lena.user_id = user
        self.lena.user_id = False  # the work contact stays the one of the login
        self.change_there(work_email="somebody@else.example")
        self.assertEqual((user.email, self.there["work_email"], self.jobs._compare()), ("lena@example.com", "lena@example.com", 0))

    def test_the_same_email_in_another_spelling(self):
        self.lena.user_id = self.login(email="Lena@Example.com")
        self.jobs._compare()
        self.run_queue()
        self.change_there(work_email="lena@example.com")  # some automation there, which would do it again each time
        self.assertEqual((self.lena.work_email, self.there["work_email"], self.jobs._compare()), ("Lena@Example.com", "lena@example.com", 0))

    def test_a_login_on_both_sides(self):
        user = self.login(email="lena@example.com")
        self.lena.user_id, self.login_there = user, True
        self.change_there(work_email="lena@office.example")
        self.assertEqual((user.email, self.there["work_email"], self.jobs._compare()), ("lena@example.com", "lena@office.example", 0), "each keeps its own")
        user.email = "lena@home.example"
        self.jobs._compare()
        self.run_queue()
        self.assertEqual((self.there["work_email"], self.jobs._compare()), ("lena@office.example", 0))

    def test_a_contact_with_the_email_of_somebody_elses_login(self):
        user = self.login(email="office@example.com")
        self.change_there(work_email="office@example.com")
        self.assertEqual((self.lena.work_email, bool(self.lena.user_id)), ("office@example.com", False), "the same address doesn't connect them")
        self.change_there(work_email="somebody@else.example")
        self.assertEqual((self.lena.work_email, user.email), ("somebody@else.example", "office@example.com"))

    def test_only_who_may_change_logins_gives_one_an_email(self):
        user = self.login()
        self.lena.with_user(new_test_user(self.env, "officer", "hr.group_hr_user")).user_id = user
        self.assertEqual((user.email, user.phone), (False, "555 0100"))
        self.assertEqual(self.jobs._compare(), 1)
        self.run_queue()
        self.assertEqual((self.there["work_email"], self.jobs._compare()), ("lena@example.com", 0), "Enterprise keeps what it has")

    def test_a_missed_change_there_still_comes_in(self):
        self.there["job_title"] = "Shop lead"
        self.assertEqual(self.jobs._compare(), 1)
        self.run_queue()
        self.assertEqual(self.lena.job_title, "Shop lead")
        self.assertEqual(self.jobs._compare(), 0)
