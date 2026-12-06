# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import models
from odoo.tools import float_round


class ResCurrency(models.Model):
    _inherit = "res.currency"

    def _account_currency_price_precision(self):
        return self.price_precision

    def _account_currency_round_price(self, value):
        return float_round(value, precision_digits=self.price_precision)
