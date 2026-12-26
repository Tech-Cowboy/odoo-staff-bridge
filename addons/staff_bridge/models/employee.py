from odoo import api, fields, models

# The only things that travel. Hours, shifts and time off stay here.
SHARED = ["name", "work_email", "work_phone", "job_title"]


class Employee(models.Model):
    _inherit = "hr.employee"

    bridge_contact = fields.Integer("Contact in Enterprise", copy=False, readonly=True, groups="hr.group_hr_user")
    bridge_agreed = fields.Json(copy=False, groups="hr.group_hr_user")  # what both sides last agreed on

    _bridge_contact_once = models.UniqueIndex("(bridge_contact) WHERE bridge_contact > 0")

    def _has_field_access(self, field, operation):
        """The bridge changes with its key the contact whose number stands here. So only the bridge says which one that is, and nobody can put in
        another number over Odoo's API. For the form alone, `readonly` would do."""
        return super()._has_field_access(field, operation) and (operation == "read" or self.env.su or field.name not in ("bridge_contact", "bridge_agreed"))

    def write(self, vals):
        """Somebody changed an employee here: tell Enterprise. Odoo's API passes arguments by name, so this one has to be called vals."""
        if vals.get("user_id"):
            self._bridge_fill_login(self.env["res.users"].browse(vals["user_id"]))
        result = super().write(vals)
        if not self.env.context.get("from_bridge") and any(name in vals for name in SHARED):
            for employee in self.sudo().filtered("bridge_contact"):
                self.env["staff.bridge.job"].sudo()._add("out", employee.bridge_contact)
        return result

    def _bridge_fill_login(self, user):
        """Odoo takes the email and phone of the login over to the employee, also when they are empty. So the login gets the employee's first."""
        partner = user.sudo().partner_id
        for employee in self.sudo().filtered("bridge_contact"):
            known = {"email": employee.work_email, "phone": employee.work_phone}
            missing = {name: value for name, value in known.items() if value and not partner[name]}
            if missing:
                partner.write(missing)

    @api.model
    def _bridge_find(self, contact):
        people = self.sudo().with_context(active_test=False, from_bridge=True)
        return people.search([("bridge_contact", "=", contact)], limit=1)

    @api.model
    def _bridge_in(self, contact):
        """Enterprise -> Community. We read the contact ourselves; the webhook only said where to look."""
        rows = self.env["staff.bridge.enterprise"].contacts([("id", "=", contact)])
        employee = self._bridge_find(contact)
        if not rows or not rows[0]["on_staff"]:
            if employee.active:
                employee.active = False
                return f"{employee.name}: archived"
            return "Not on staff, nothing to do"

        theirs = rows[0]["values"]
        if not employee:
            employee = employee.create({**theirs, "bridge_contact": contact, "bridge_agreed": theirs})
            return f"{employee.name}: added"

        # Take over what changed there, unless it was also changed here. Then ours wins.
        agreed = employee.bridge_agreed or {}
        news = {n: v for n, v in theirs.items() if v != agreed.get(n) and (employee[n] or False) == agreed.get(n)}
        back = not employee.active
        employee.write({**news, "active": True, "bridge_agreed": {**agreed, **news}})
        return f"{employee.name}: " + (", ".join(news) or ("back on staff" if back else "no change"))

    @api.model
    def _bridge_out(self, contact):
        """Community -> Enterprise. Only the fields that changed."""
        employee = self._bridge_find(contact)
        if not employee:
            return "Deleted here in the meantime, nothing to do"
        ours = {name: employee[name] or False for name in SHARED}
        agreed = employee.bridge_agreed or {}
        news = {name: value for name, value in ours.items() if value != agreed.get(name)}
        if news:
            self.env["staff.bridge.enterprise"].write_back(contact, news)
            employee.bridge_agreed = ours
        return f"{employee.name}: " + (", ".join(news) + " sent" if news else "no change")
