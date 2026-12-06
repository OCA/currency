# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestSaleUnitPrice(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.currency = cls.env["res.currency"].create(
            {"name": "XSU", "symbol": "SU", "rounding": 0.01, "active": True}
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
        cls.partner = cls.env["res.partner"].create({"name": "Sale Partner"})
        cls.product = cls.env["product.product"].create(
            {
                "name": "Sale Product",
                "list_price": 1.23456,
                "sale_ok": True,
                "taxes_id": [(6, 0, [])],
            }
        )
        cls.pricelist = cls.env["product.pricelist"].create(
            {"name": "Sale Pricelist", "currency_id": cls.currency.id}
        )

    def _create_order(self):
        return self.env["sale.order"].create(
            {
                "partner_id": self.partner.id,
                "pricelist_id": self.pricelist.id,
                "order_line": [
                    (
                        0,
                        0,
                        {
                            "product_id": self.product.id,
                            "product_uom_qty": 1.0,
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
