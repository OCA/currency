# Copyright 2026 La Casa del Carpintero
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl.html).

from odoo import fields, models


class ResCompany(models.Model):
    _inherit = "res.company"

    currency_rate_daily_notice = fields.Boolean(
        string="Ask for the exchange rate every morning",
        default=True,
        help="When a provider publishes the exchange rate of a day, the users "
        "who can set it get an activity to accept it or set their own. They "
        "can dismiss it: the rate is always asked before posting a customer "
        "document in a foreign currency.",
    )
