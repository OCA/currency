# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestAccountUnitPriceCurrency(TransactionCase):
    def _product_price_precision(self):
        return self.env["decimal.precision"].precision_get("Product Price")

    def test_default_from_product_price(self):
        currency = self.env["res.currency"].create(
            {"name": "XPP", "symbol": "P", "rounding": 0.01}
        )
        self.assertEqual(currency.price_precision, self._product_price_precision())

    def test_existing_currency_has_default(self):
        currency = self.env.ref("base.USD")
        self.assertEqual(currency.price_precision, self._product_price_precision())

    def test_price_precision_is_configurable(self):
        currency = self.env["res.currency"].create(
            {"name": "XPQ", "symbol": "Q", "rounding": 0.0001}
        )
        currency.price_precision = 4
        self.assertEqual(currency.price_precision, 4)
