import hmac

from odoo import http
from odoo.http import request


class Hook(http.Controller):

    @http.route("/bridge/hook/<string:secret>", type="http", auth="public", methods=["POST"], csrf=False, save_session=False)
    def hook(self, secret):
        """Enterprise tells us which contact was saved. We note the number, and answer right away."""
        ours = request.env["ir.config_parameter"].sudo().get_str("staff_bridge.secret")
        if not ours or not hmac.compare_digest(secret.encode(), ours.encode()):
            return request.make_json_response({"status": "wrong address"}, status=404)
        message = request.get_json_data()
        contact = message.get("_id") if isinstance(message, dict) and message.get("_model") == "res.partner" else None
        if type(contact) is not int or contact <= 0:
            return request.make_json_response({"status": "ignored"})
        request.env["staff.bridge.job"].sudo()._add("in", contact)
        return request.make_json_response({"status": "in the queue"})
