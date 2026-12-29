# Copyright 2026 La Casa del Carpintero
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl.html).

from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    currency_rate_daily_notice = fields.Boolean(
        related="company_id.currency_rate_daily_notice",
        readonly=False,
    )
