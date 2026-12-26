-- Odoo runs this when a copy of the database is neutralized. Without the key, the copy can neither read from the real Enterprise nor change it.
-- The secret goes too, as such copies are handed around. The copy gets a webhook address of its own when somebody opens the settings.
DELETE FROM ir_config_parameter
 WHERE key IN ('staff_bridge.key', 'staff_bridge.secret');
