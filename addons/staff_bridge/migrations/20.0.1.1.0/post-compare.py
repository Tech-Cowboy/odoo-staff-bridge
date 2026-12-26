"""The scheduled jobs are only written when the module is installed, so an existing one is changed here. One that was changed by hand stays."""
OLD = "model._compare() if env['ir.config_parameter'].sudo().get_str('staff_bridge.key') else None"


def migrate(cr, version):
    cr.execute("""
        UPDATE ir_act_server SET code = 'model._compare_by_the_clock()'
         WHERE code = %s
           AND id IN (SELECT ir_actions_server_id FROM ir_cron
                       WHERE id IN (SELECT res_id FROM ir_model_data WHERE module = 'staff_bridge' AND name = 'cron_compare'))
    """, [OLD])
