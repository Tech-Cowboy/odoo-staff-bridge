"""Those who came over the bridge before this version."""
from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {"active_test": False, "from_bridge": True})
    people = env["hr.employee"].search([("bridge_contact", ">", 0)])
    # The queue has no time zone, so they stood on UTC. Whoever has a login has got the time zone of the login.
    people.filtered(lambda person: not person.user_id).version_ids.filtered(lambda version: version.tz == "UTC").write({"tz": people._bridge_zone()})
    # From now on we remember whether Staff was ticked, so that somebody who is archived here stays archived.
    for person in people:
        person.bridge_agreed = {**(person.bridge_agreed or {}), "on_staff": person.active}
