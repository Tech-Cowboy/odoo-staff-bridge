from odoo import api, fields, models

from .enterprise import EnterpriseError

# The only things that travel. Hours, shifts and time off stay here.
SHARED = ["name", "work_email", "work_phone", "job_title"]


class Employee(models.Model):
    _inherit = "hr.employee"

    bridge_contact = fields.Integer("Contact in Enterprise", copy=False, readonly=True, groups="hr.group_hr_user")
    # What Enterprise had when both sides were last settled, and in "on_staff" whether the box was ticked. Under "here" stands what we had then,
    # if that was something else and stays so.
    bridge_agreed = fields.Json(copy=False, groups="hr.group_hr_user")

    _bridge_contact_once = models.UniqueIndex("(bridge_contact) WHERE bridge_contact > 0")

    def _has_field_access(self, field, operation):
        """The bridge changes with its key the contact whose number stands here. So only the bridge says which one that is, and nobody can put in
        another number over Odoo's API. For the form alone, `readonly` would do."""
        return super()._has_field_access(field, operation) and (operation == "read" or self.env.su or field.name not in ("bridge_contact", "bridge_agreed"))

    def write(self, vals):
        """Somebody changed an employee here: tell Enterprise. Odoo's API passes arguments by name, so this one has to be called vals."""
        if vals.get("user_id"):
            self.check_access("write")
            self._bridge_fill_login(self.env["res.users"].browse(vals["user_id"]))
        result = super().write(vals)
        if not self.env.context.get("from_bridge") and any(name in vals for name in SHARED):
            for employee in self.sudo().filtered("bridge_contact"):
                self.env["staff.bridge.job"].sudo()._add("out", employee.bridge_contact)
        return result

    def _bridge_fill_login(self, user):
        """Odoo takes the email and phone of the login over to the employee, also when they are empty. So the login gets the employee's first. The
        email only from somebody who may change logins, because the link for a new password goes there."""
        partner, free = user.sudo().partner_id, user.has_access("write")
        for employee in self.sudo().filtered("bridge_contact"):
            known = {"email": free and employee.work_email, "phone": employee.work_phone}
            missing = {name: value for name, value in known.items() if value and not partner[name]}
            if missing:
                partner.write(missing)

    @api.model
    def _bridge_find(self, contact):
        people = self.sudo().with_context(active_test=False, from_bridge=True)
        return people.search([("bridge_contact", "=", contact)], limit=1)

    @api.model
    def _bridge_zone(self):
        """The queue has no time zone, and Odoo would put everybody on UTC. Then the hours of an evening land on the next day. A new company says
        UTC as well, whatever its address, and then the administrator's is the better guess."""
        zone, administrator = self.env.company.tz, self.env.ref("base.user_admin", raise_if_not_found=False)
        return zone if zone and zone != "UTC" else administrator and administrator.sudo().tz or "UTC"

    def _bridge_login(self):
        """The login behind the work contact. Also one that is archived, or that was taken from the employee: Odoo leaves them the login's contact."""
        return self.user_id or self.work_contact_id.with_context(active_test=False).user_ids

    def _bridge_values(self):
        return {name: self[name] or False for name in SHARED}

    def _bridge_changed(self):
        """What was changed here since both sides were last settled."""
        agreed = self.bridge_agreed or {}
        before = {**agreed, **agreed.get("here", {})}
        return [name for name, value in self._bridge_values().items() if value != before.get(name)]

    def _bridge_way(self, row):
        """For the comparison: which way a change still has to go, "in" or "out". Nothing if both sides match, or differ and are to stay so."""
        agreed = self.bridge_agreed or {}
        if not row:
            return "in" if self.active or agreed.get("on_staff") else None
        if not self.active:  # not here yet, back again, or archived here. The last one is told once
            return None if agreed.get("on_staff") and "on_staff" in agreed.get("here", {}) else "in"
        ours, changed = self._bridge_values(), self._bridge_changed()
        differ = {name: value for name, value in row["values"].items() if value != ours[name]}
        if any(value != agreed.get(name) for name, value in differ.items()):
            return "in"
        # Enterprise still has what both agreed on, so the change was made here, for example through the login.
        return "out" if any(name in changed for name in differ) else None

    def _bridge_settle(self, there, here):
        """Remember what Enterprise has now, and what we have where that stays different."""
        here = {name: value for name, value in here.items() if name in SHARED}
        self.bridge_agreed = {**there, "on_staff": True, **({"here": here} if here else {})}

    @api.model
    def _bridge_in(self, contact):
        """Enterprise -> Community. We read the contact ourselves; the webhook only said where to look."""
        rows = self.env["staff.bridge.enterprise"].contacts([("id", "=", contact)])
        employee = self._bridge_find(contact)
        agreed = employee.bridge_agreed or {}
        here = agreed.get("here", {})
        if not rows or not rows[0]["on_staff"]:
            if employee.active:
                employee.write({"active": False, "bridge_agreed": {**agreed, "on_staff": False}})
                return f"{employee.name}: archived"
            if employee:
                employee.bridge_agreed = {**agreed, "on_staff": False}
            return "Not on staff, nothing to do"

        theirs = rows[0]["values"]
        if not employee:
            employee = employee.create({**theirs, "tz": self._bridge_zone(), "bridge_contact": contact})
            employee._bridge_settle(theirs, {})
            return f"{employee.name}: added"
        if not employee.active and agreed.get("on_staff"):  # the box isn't ticked anew, so somebody archived the employee here, and that counts
            employee.bridge_agreed = {**agreed, "here": {**here, "on_staff": False}}
            return f"{employee.name}: archived here, but Staff is still ticked in Enterprise. Untick it there, or unarchive the employee here"

        # Take over what changed there, unless it was also changed here. Then ours wins, and goes there. For somebody who comes back, theirs wins.
        back = not employee.active
        ours, changed, news, said = employee._bridge_values(), employee._bridge_changed(), {}, ""
        for name, value in theirs.items():
            if value == agreed.get(name) and value != ours[name]:
                continue  # nothing new there. What we have was changed here, or stays different
            here.pop(name, None)
            if value == ours[name]:
                continue
            if name == "work_email" and employee._bridge_login():
                # The link for a new password goes to this address. Whoever may edit contacts there could get into any login here.
                said = ". The email stays as it is here, because a login belongs to it"
                if not ours[name] or rows[0].get("login") or ours[name].lower() == (value or "").lower():
                    here[name] = ours[name]  # nothing to send back, a login there as well, or the same in another spelling. Each keeps its own
            elif back or name not in changed:
                news[name] = value
        employee.write({**news, "active": True})
        employee._bridge_settle(theirs, here)
        if employee._bridge_changed():
            self.env["staff.bridge.job"]._add("out", contact)
        return f"{employee.name}: " + (", ".join(news) or ("back on staff" if back else "no change")) + said

    @api.model
    def _bridge_out(self, contact):
        """Community -> Enterprise. Only the fields that changed."""
        employee = self._bridge_find(contact)
        if not employee:
            return "Deleted here in the meantime, nothing to do"
        ours, agreed = employee._bridge_values(), employee.bridge_agreed or {}
        news = {name: ours[name] for name in employee._bridge_changed()}
        if not news:
            return f"{employee.name}: no change"
        if not employee.active:
            return f"{employee.name}: archived here, so nothing was sent"
        rows = self.env["staff.bridge.enterprise"].contacts([("id", "=", contact)])
        if not rows or not rows[0]["on_staff"]:  # the comparison archives the employee
            return f"{employee.name}: not on staff in Enterprise any more, so nothing was sent"

        theirs, login = rows[0]["values"], rows[0].get("login")
        agreed.update({name: theirs[name] for name in news})
        here = {name: value for name, value in agreed.pop("here", {}).items() if name not in news}
        news = {name: value for name, value in news.items() if value != theirs[name]}
        said, asked = "", ", ".join(news)
        if "work_email" in news and (login or not news["work_email"] and employee._bridge_login()):
            # Never the email of a login there, for the same reason as in _bridge_in. And if a login here has none, Enterprise keeps what it has.
            here["work_email"] = news.pop("work_email")
            said = ". The email stays as it is there, because " + ("a login belongs to it" if login else "the login here has none")
        try:
            if news:
                self.env["staff.bridge.enterprise"].write_back(contact, news)
        except EnterpriseError as error:
            if not login or error.status != 403:
                raise
            # Odoo lets only those who manage users change the contact of somebody with a login. Trying again wouldn't help.
            employee._bridge_settle(agreed, {**here, **news})
            return f"{employee.name} has a login in Enterprise, so only an administrator can change that contact there. Not sent: {asked}"
        employee._bridge_settle({**agreed, **news}, here)
        return f"{employee.name}: " + (", ".join(news) + " sent" if news else "no change") + said
