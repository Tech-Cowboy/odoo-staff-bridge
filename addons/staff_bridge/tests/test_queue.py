import runpy
from datetime import date
from unittest.mock import patch

from odoo import fields
from odoo.tests import TransactionCase, tagged
from odoo.tools import file_path

from ..models.enterprise import EnterpriseError

SILENT = "Enterprise did not answer (ConnectTimeout). Check the address."


@tagged("at_install", "-post_install")  # before other modules add their own work to the queue
class TestQueue(TransactionCase):
    """A stand-in for Enterprise with three contacts, no network. asked counts how often it was asked, unticked are those who aren't on staff,
    logins those who have a login there, and refused those the bridge user may not change."""

    def setUp(self):
        super().setUp()
        self.there = {number: {"name": name, "work_email": False, "work_phone": False, "job_title": False} for number, name in ((7, "Lena Marsh"), (8, "Owen Pryce"), (9, "Dana Whitlock"))}
        self.asked, self.meanwhile, self.unticked, self.logins, self.refused = [], lambda: None, set(), set(), set()
        self.put("staff.bridge.enterprise", "contacts", self.answer)
        self.put("staff.bridge.enterprise", "write_back", self.write_back)
        self.put("ir.cron", "_commit_progress", lambda *_args, **_more: None)  # the queue saves after every job
        self.env["hr.employee"].search([("bridge_contact", ">", 0)]).with_context(from_bridge=True).bridge_contact = 0
        self.jobs = self.env["staff.bridge.job"]
        self.jobs.search([]).unlink()

    def put(self, model, name, new):
        self.startPatcher(patch.object(self.registry[model], name, new))

    def answer(self, domain):
        self.asked.append(domain)
        rows = [{"contact": number, "on_staff": number not in self.unticked, "login": number in self.logins, "values": dict(values)} for number, values in self.there.items() if not domain or number == domain[0][2]]
        self.meanwhile()
        return rows

    def write_back(self, contact, values):
        if contact in self.refused:
            raise EnterpriseError("Enterprise said 403: you may not", 403)
        self.there[contact].update(values)

    def person(self, contact):
        return self.env["hr.employee"].with_context(active_test=False).search([("bridge_contact", "=", contact)])

    def bring(self, *contacts):
        """Their webhooks arrive, and what follows from them is done as well."""
        for contact in contacts:
            self.jobs._add("in", contact)
        self.jobs._run_queue()
        self.jobs._run_queue()

    def last(self):
        return self.jobs.search([], limit=1).result

    def test_changes_that_wait_together_are_one_question(self):
        for _webhook in range(3):
            self.jobs._add("in", 7)
        self.jobs._run_queue()
        self.assertEqual((len(self.asked), self.jobs.search([]).mapped("state"), self.person(7).name), (1, ["done"] * 3, "Lena Marsh"))

    def test_a_change_while_the_last_one_is_being_read(self):
        def renamed():
            self.meanwhile = lambda: None
            self.there[7]["name"] = "Lena Brook"
            self.jobs._add("in", 7)
        self.meanwhile = renamed
        self.jobs._add("in", 7)
        self.jobs._run_queue()
        self.assertEqual(self.person(7).name, "Lena Marsh")
        self.jobs._run_queue()
        self.assertEqual(self.person(7).name, "Lena Brook")

    def test_no_answer(self):
        self.put("staff.bridge.enterprise", "contacts", lambda _self, domain: (self.asked.append(domain), (_ for _ in ()).throw(EnterpriseError(SILENT))))
        for number in (7, 7, 8, 9):
            self.jobs._add("in", number)
        self.jobs._run_queue()
        jobs = self.jobs.search([], order="id")
        self.assertEqual((len(self.asked), jobs.mapped("tries"), set(jobs.mapped("state"))), (1, [1, 1, 0, 0], {"waiting"}), "the others don't wait for an answer as well")
        self.assertTrue(jobs[1].next_try > fields.Datetime.now() >= jobs[2].next_try)

    def test_the_comparison_goes_on_after_trouble(self):
        self.env["ir.config_parameter"].set_str("staff_bridge.key", "test")
        self.assertIn("_compare_by_the_clock", self.env.ref("staff_bridge.cron_compare").code)
        with patch.object(self.registry["staff.bridge.enterprise"], "contacts", lambda *_args: []), self.assertLogs("odoo.addons.staff_bridge.models.job", "WARNING"):
            self.jobs._compare_by_the_clock()  # no error, because Odoo switches off a job that fails for a week
        self.jobs._compare_by_the_clock()
        self.jobs._compare_by_the_clock()
        self.assertEqual(sorted(self.jobs.search([]).mapped("contact")), [7, 8, 9], "found again, queued once")

    def test_deleted_before_it_was_sent(self):
        self.jobs._add("in", 8)
        self.jobs._run_queue()
        self.person(8).work_phone = "555 0101"
        self.person(8).unlink()
        self.jobs._run_queue()
        self.assertEqual((self.jobs.search([], limit=1).result, self.there[8]["name"]), ("Deleted here in the meantime, nothing to do", "Owen Pryce"))

    def test_the_api_can_change_an_employee(self):
        self.jobs._add("in", 9)
        self.jobs._run_queue()
        self.person(9).write(vals={"work_phone": "555 0102"})  # this is how it arrives: every argument by its name
        self.jobs._run_queue()
        self.assertEqual(self.there[9]["work_phone"], "555 0102")

    def test_nothing_is_sent_about_somebody_who_left(self):
        self.jobs._add("in", 8)
        self.jobs._run_queue()
        self.unticked = {8}  # and the webhook got lost
        self.person(8).work_phone = "555 0101"
        self.jobs._run_queue()
        self.assertEqual((self.last(), self.there[8]["work_phone"]), ("Owen Pryce: not on staff in Enterprise any more, so nothing was sent", False))
        self.jobs._add("in", 8)
        self.jobs._run_queue()
        self.person(8).job_title = "Baker"
        self.jobs._run_queue()
        self.assertEqual((self.last(), self.there[8]["job_title"]), ("Owen Pryce: archived here, so nothing was sent", False))

        self.unticked, self.there[8]["work_phone"] = set(), "555 0102"
        self.jobs._add("in", 8)
        self.jobs._run_queue()
        self.jobs._run_queue()
        self.assertEqual((self.person(8).active, self.person(8).work_phone, self.there[8]["job_title"]), (True, "555 0102", "Baker"), "back, with the newer number")

    def test_the_time_zone(self):
        """On UTC, the hours of an evening in Los Angeles would land on the next day."""
        self.env.ref("base.user_admin").tz = "America/Los_Angeles"
        for contact, company, expected in ((7, "UTC", "America/Los_Angeles"), (8, "Europe/Vienna", "Europe/Vienna")):
            self.env.company.tz = company
            self.jobs._add("in", contact)
            self.jobs._run_queue()
            self.assertEqual((self.person(contact).tz, self.person(contact).resource_id.tz), (expected, expected))
        evening = self.env["hr.attendance"].create({"employee_id": self.person(7).id, "check_in": "2026-12-24 02:00:00", "check_out": "2026-12-24 05:00:00"})
        self.assertEqual(evening.date, date(2026, 12, 23))

    def test_the_update_corrects_the_time_zone(self):
        for contact in self.there:
            self.jobs._add("in", contact)
        self.jobs._run_queue()
        lena, owen, dana = map(self.person, (7, 8, 9))
        by_hand = lena.create({"name": "Mia Holt"})
        dana.user_id = self.env["res.users"].create({"name": "Dana Whitlock", "login": "dana"})
        (lena | dana | by_hand).tz = "UTC"
        owen.tz, self.env.company.tz = "Asia/Tokyo", "Europe/Vienna"
        owen.active = False
        for person in (lena, owen):
            person.bridge_agreed = {name: value for name, value in person.bridge_agreed.items() if name != "on_staff"}  # as it was before
        self.env.flush_all()
        runpy.run_path(file_path("staff_bridge/migrations/20.0.1.1.0/post-people.py"))["migrate"](self.env.cr, "20.0.1.0.3")
        self.env.invalidate_all()
        self.assertEqual([lena.tz, owen.tz, dana.tz, by_hand.tz], ["Europe/Vienna", "Asia/Tokyo", "UTC", "UTC"])
        self.assertEqual((lena.bridge_agreed["on_staff"], owen.bridge_agreed["on_staff"], by_hand.bridge_agreed), (True, False, False))

    def test_a_number_changed_on_both_sides(self):
        self.bring(7)
        self.person(7).work_contact_id.phone = "555 0111"  # through the login, which makes no job
        self.there[7]["work_phone"] = "555 0222"
        self.bring(7)
        self.assertEqual((self.person(7).work_phone, self.there[7]["work_phone"]), ("555 0111", "555 0111"), "ours wins, and goes there")

        self.person(7).work_contact_id.phone = self.there[7]["work_phone"] = "555 0333"  # both enter the same
        self.bring(7)
        self.there[7]["work_phone"] = "555 0444"
        self.bring(7)
        self.assertEqual(self.person(7).work_phone, "555 0444", "the next one arrives")

        self.person(7).work_contact_id.phone, self.there[7]["work_phone"], self.there[7]["job_title"] = "555 0111", "555 0222", "Baker"
        self.unticked = {8, 9}
        self.assertEqual(self.jobs._compare(), 1)  # the same when only the comparison finds it
        self.jobs._run_queue()
        self.jobs._run_queue()
        self.assertEqual((self.there[7]["work_phone"], self.person(7).job_title, self.jobs._compare()), ("555 0111", "Baker", 0))

    def test_archived_here_stays_archived(self):
        self.bring(7, 8, 9)
        self.person(8).active = False
        self.assertEqual(self.jobs._compare(), 1)
        self.jobs._run_queue()
        self.assertEqual((self.person(8).active, self.last()), (False, "Owen Pryce: archived here, but Staff is still ticked in Enterprise. Untick it there, or unarchive the employee here"))
        self.assertEqual(self.jobs._compare(), 0, "told once")
        self.there[8]["work_phone"] = "555 0101"
        self.bring(8)
        self.assertEqual((self.person(8).active, self.jobs._compare()), (False, 0), "somebody saved the contact there")

        self.unticked = {8}
        self.bring(8)
        self.unticked = set()
        self.bring(8)
        self.assertEqual((self.person(8).active, self.person(8).work_phone), (True, "555 0101"), "ticked anew")

        self.person(8).active = False
        self.unticked = {8}  # and both webhooks got lost
        self.assertEqual(self.jobs._compare(), 1)
        self.jobs._run_queue()
        self.assertEqual(self.jobs._compare(), 0)
        self.unticked = set()
        self.assertEqual(self.jobs._compare(), 1)
        self.jobs._run_queue()
        self.assertEqual((self.person(8).active, self.jobs._compare()), (True, 0))

        self.person(8).active = False
        self.bring(8)
        self.person(8).active = True  # changed their mind here
        self.assertEqual((self.jobs._compare(), self.person(8).active), (0, True))

    def test_somebody_with_a_login_in_enterprise(self):
        """Odoo lets only administrators change that contact. And its email is where the link for a new password goes."""
        self.bring(9)
        self.logins = self.refused = {9}
        self.person(9).write({"work_phone": "555 0103", "work_email": "dana@example.com"})
        self.jobs._run_queue()
        self.assertEqual((self.jobs.search([], limit=1).state, self.there[9]["work_phone"], self.there[9]["work_email"]), ("done", False, False))
        self.assertEqual(self.last(), "Dana Whitlock has a login in Enterprise, so only an administrator can change that contact there. Not sent: work_email, work_phone")
        self.unticked = {7, 8}
        self.assertEqual((self.jobs._compare(), self.person(9).work_phone), (0, "555 0103"), "not every hour again")
        self.there[9]["work_phone"] = "555 0104"
        self.bring(9)
        self.assertEqual((self.person(9).work_phone, self.jobs._compare()), ("555 0104", 0), "from there, it comes")

        self.refused = set()  # the key of an administrator
        self.person(9).write({"work_phone": "555 0105", "work_email": "dana@else.example"})
        self.jobs._run_queue()
        self.assertEqual((self.there[9]["work_phone"], self.there[9]["work_email"], self.jobs._compare()), ("555 0105", False, 0))
        self.assertEqual(self.last(), "Dana Whitlock: work_phone sent. The email stays as it is there, because a login belongs to it")

        self.logins, self.refused = set(), {9}  # any other refusal is a problem to look at
        self.person(9).work_phone = "555 0106"
        self.jobs._run_queue()
        self.assertEqual((self.jobs.search([], limit=1).state, self.last()), ("waiting", "Enterprise said 403: you may not"))
