import logging
from datetime import timedelta

from odoo import api, fields, models

from .employee import SHARED
from .enterprise import NO_ANSWER, EnterpriseError

_logger = logging.getLogger(__name__)

TRIES = 8


class Job(models.Model):
    _name = "staff.bridge.job"
    _description = "Staff Bridge Job"
    _order = "id desc"

    direction = fields.Selection([("in", "From Enterprise"), ("out", "To Enterprise")], required=True)
    contact = fields.Integer("Contact number", required=True)
    state = fields.Selection([("waiting", "Waiting"), ("done", "Done"), ("failed", "Needs attention")], default="waiting", required=True, index=True)
    result = fields.Char()
    tries = fields.Integer()
    next_try = fields.Datetime(default=fields.Datetime.now, required=True)

    @api.model
    def _add(self, direction, contact):
        """Every change gets its own job. Leaving one out because another is waiting would lose the change if that one is being done right now."""
        self.create({"direction": direction, "contact": contact})
        self.env.ref("staff_bridge.cron_queue").sudo()._trigger()

    @api.model
    def _run_queue(self):
        """Every job is saved as soon as it is done. If more than 100 are waiting, it goes on right away."""
        due, cron = [("state", "=", "waiting"), ("next_try", "<=", fields.Datetime.now())], self.env["ir.cron"]
        for job in self.search(due, order="id", limit=100):
            job._run()
            cron._commit_progress(1)
            if (job.result or "").startswith(NO_ANSWER):
                return  # each of the others would wait for an answer as well. They go on when this one is tried again.
        cron._commit_progress(remaining=self.search_count(due))

    def _run(self):
        if self.state != "waiting" or self.next_try > fields.Datetime.now():
            return  # went along with an earlier one, or has to wait together with it
        # A job reads the latest values, so it does the work of all that wait for the same contact. Newer ones, which we can't see yet, stay.
        jobs = self | self.search([("direction", "=", self.direction), ("contact", "=", self.contact), ("state", "=", "waiting")])
        people = self.env["hr.employee"]
        self.tries += 1
        try:
            with self.env.cr.savepoint():
                result = people._bridge_in(self.contact) if self.direction == "in" else people._bridge_out(self.contact)
            jobs.write({"state": "done", "result": result})
        except Exception as error:  # one bad contact must not stop the others
            later = fields.Datetime.now() + timedelta(minutes=2 ** self.tries)
            jobs.write({"state": "failed" if self.tries >= TRIES else "waiting", "tries": self.tries, "result": str(error)[:300], "next_try": later})
            self.env.ref("staff_bridge.cron_queue").sudo()._trigger(later)

    def action_try_again(self):
        self.write({"state": "waiting", "tries": 0, "next_try": fields.Datetime.now()})
        self.env.ref("staff_bridge.cron_queue").sudo()._trigger()

    @api.model
    def _compare_by_the_clock(self):
        """Once an hour. Odoo switches off a scheduled job that fails for a week, and with the next API key nobody would think of switching it
        on again. So this one doesn't fail."""
        if not self.env["staff.bridge.enterprise"]._setting("key"):
            return  # not set up yet
        try:
            with self.env.cr.savepoint():
                self._compare()
        except Exception as error:
            _logger.warning("Contacts and staff were not compared: %s", error)

    @api.model
    def _compare(self):
        """The safety net: read both lists in full, and queue whatever is different."""
        rows = self.env["staff.bridge.enterprise"].contacts([])
        if not rows:  # there are always contacts, so the bridge user lost its rights. Going on would archive everybody.
            raise EnterpriseError("Enterprise showed no contacts at all, so nothing was changed. Check the rights of the bridge user.")
        there = {row["contact"]: row["values"] for row in rows if row["on_staff"]}
        staff = self.env["hr.employee"].sudo().search([("bridge_contact", ">", 0)])
        here = {person.bridge_contact: {name: person[name] or False for name in SHARED} for person in staff}
        different = [contact for contact in there.keys() | here.keys() if there.get(contact) != here.get(contact)]
        agreed = {person.bridge_contact: person.bridge_agreed for person in staff}
        # What waits already is found again and again, there one job is enough.
        waiting = {(job.direction, job.contact) for job in self.search([("state", "=", "waiting")])}
        for contact in different:
            # Enterprise still has what both agreed on, so the change was made here, for example through the login.
            ours = contact in here and there.get(contact) == agreed.get(contact)
            direction = "out" if ours else "in"
            if (direction, contact) not in waiting:
                self._add(direction, contact)
        return len(different)

    @api.model
    def action_compare(self):
        self.check_access("write")
        count = self.sudo()._compare()
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": "Staff Bridge",
                "message": f"{count} different, now in the queue." if count else "Both sides match.",
                "type": "warning" if count else "success",
                "sticky": True,
            },
        }
