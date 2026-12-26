import secrets

from odoo import api, fields, models

from .enterprise import EnterpriseError


class Settings(models.TransientModel):
    _inherit = "res.config.settings"

    bridge_url = fields.Char("Enterprise address", config_parameter="staff_bridge.url")
    bridge_db = fields.Char("Database name", config_parameter="staff_bridge.db")
    bridge_key = fields.Char("API key", config_parameter="staff_bridge.key")
    bridge_field = fields.Char("Staff field", config_parameter="staff_bridge.field", default="x_studio_staff")
    bridge_public_url = fields.Char("Our public address", config_parameter="staff_bridge.public_url")
    bridge_webhook = fields.Char("Webhook address", compute="_compute_bridge_webhook")

    @api.depends("bridge_public_url")
    def _compute_bridge_webhook(self):
        params = self.env["ir.config_parameter"].sudo()
        secret = params.get_str("staff_bridge.secret")
        if not secret:
            secret = secrets.token_urlsafe(24)
            params.set_str("staff_bridge.secret", secret)
        for settings in self:
            address = (settings.bridge_public_url or "").strip().rstrip("/")
            settings.bridge_webhook = f"{address}/bridge/hook/{secret}" if address else False

    def action_bridge_test(self):
        """Save what is on the screen, then ask Enterprise one harmless question."""
        self.check_access("write")
        self.set_values()
        try:
            count = self.env["staff.bridge.enterprise"].staff_count()
            message, kind = f"Connected. Contacts marked as staff: {count}", "success"
        except EnterpriseError as error:
            message, kind = str(error), "danger"
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {"title": "Staff Bridge", "message": message, "type": kind, "sticky": True},
        }
