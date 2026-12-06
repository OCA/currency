# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import models


class ResCurrency(models.Model):
    _inherit = "res.currency"

    def _account_currency_price_precision(self):
        return None

    def _account_currency_round_price(self, value):
        return value
