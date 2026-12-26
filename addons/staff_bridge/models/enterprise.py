import requests

from odoo import api, models


NO_ANSWER = "Enterprise did not answer"


class EnterpriseError(Exception):
    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


class Enterprise(models.AbstractModel):
    """What happens here happens with the key of the bridge user. So nobody may call it from a browser or over Odoo's API: a method either begins
    with an underscore, or it has @api.private."""
    _name = "staff.bridge.enterprise"
    _description = "Talks to Odoo Enterprise"

    def _setting(self, name):
        return self.env["ir.config_parameter"].sudo().get_str(f"staff_bridge.{name}").strip()

    def _call(self, method, **values):
        """One call to the JSON-2 API: POST /json/2/<model>/<method>"""
        url = f"{self._setting('url').rstrip('/')}/json/2/res.partner/{method}"
        headers = {
            "Authorization": f"bearer {self._setting('key')}",
            "X-Odoo-Database": self._setting("db"),
        }
        try:
            answer = requests.post(url, json=values, headers=headers, timeout=20)
        except requests.RequestException as error:
            raise EnterpriseError(f"{NO_ANSWER} ({type(error).__name__}). Check the address.") from error
        if answer.status_code == 401:
            raise EnterpriseError("Enterprise said 401: the API key is wrong or has expired.", 401)
        try:
            data = answer.json()
        except ValueError as error:  # another part of Odoo, another website, a database that isn't there, or a server that is being restarted
            if answer.status_code >= 500:
                raise EnterpriseError(f"Enterprise said {answer.status_code}: {answer.reason}", answer.status_code) from error
            raise EnterpriseError(f"{NO_ANSWER} (a web page came instead). Check the address, such as https://mycompany.odoo.com, and the database name.") from error
        if answer.status_code != 200:
            raise EnterpriseError(f"Enterprise said {answer.status_code}: {answer.text[:200]}", answer.status_code)
        return data

    @api.private
    def staff_count(self):
        return self._call("search_count", domain=[(self._setting("field"), "=", True)])

    @api.private
    def contacts(self, domain):
        """The contacts, in our own words. 'on_staff' is the checkbox, 'login' says whether it is somebody who works in Enterprise."""
        staff = self._setting("field")
        names = ["name", "email", "phone", "function", "active", "partner_share", staff]
        rows = self._call("search_read", domain=domain, fields=names, context={"active_test": False})
        return [{
            "contact": row["id"],
            "on_staff": row[staff] and row["active"],
            "login": not row.get("partner_share", True),
            "values": {
                "name": row["name"],
                "work_email": row["email"] or False,
                "work_phone": row["phone"] or False,
                "job_title": row["function"] or False,
            },
        } for row in rows]

    @api.private
    def write_back(self, contact, values):
        theirs = {"name": "name", "work_email": "email", "work_phone": "phone", "job_title": "function"}
        self._call("write", ids=[contact], vals={theirs[ours]: value for ours, value in values.items()})
