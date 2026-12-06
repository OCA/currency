# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestPurchaseUnitPrice(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.currency = cls.env["res.currency"].create(
            {"name": "XPU", "symbol": "PU", "rounding": 0.01, "active": True}
        )
        cls.env["res.currency.rate"].create(
            {
                "currency_id": cls.currency.id,
                "name": "2016-01-01",
                "rate": 1.0,
                "company_id": cls.company.id,
            }
        )
        cls.currency.price_precision = 4
        cls.partner = cls.env["res.partner"].create({"name": "Purchase Partner"})
        cls.product = cls.env["product.product"].create(
            {
                "name": "Purchase Product",
                "standard_price": 1.23456,
                "purchase_ok": True,
                "taxes_id": [(6, 0, [])],
                "supplier_taxes_id": [(6, 0, [])],
            }
        )

    def _create_order(self):
        return self.env["purchase.order"].create(
            {
                "partner_id": self.partner.id,
                "currency_id": self.currency.id,
                "order_line": [
                    (
                        0,
                        0,
                        {
                            "product_id": self.product.id,
                            "product_qty": 1.0,
                        },
                    )
                ],
            }
        )

    def test_computed_price_uses_currency_precision(self):
        order = self._create_order()
        self.assertAlmostEqual(order.order_line.price_unit, 1.2346, places=4)

    def test_written_price_uses_currency_precision(self):
        line = self._create_order().order_line
        line.write({"price_unit": 9.87654321})
        self.assertAlmostEqual(line.price_unit, 9.8765, places=4)
