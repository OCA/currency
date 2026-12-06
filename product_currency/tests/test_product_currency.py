from unittest.mock import patch

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestProductCurrency(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company_currency = cls.env.company.currency_id
        cls.other_currency = cls.env.ref("base.EUR")
        if cls.other_currency == cls.company_currency:
            cls.other_currency = cls.env.ref("base.USD")
        cls.other_currency.active = True
        cls.env["res.currency.rate"].search(
            [
                ("currency_id", "=", cls.other_currency.id),
                ("company_id", "=", cls.env.company.id),
            ]
        ).unlink()
        cls.env["res.currency.rate"].create(
            {
                "name": fields.Date.today(),
                "currency_id": cls.other_currency.id,
                "rate": 2.0,
                "company_id": cls.env.company.id,
            }
        )

    def test_sale_and_cost_currencies_are_independent(self):
        product = self.env["product.template"].create(
            {
                "name": "Independent currencies",
                "list_price": 100.0,
                "standard_price": 40.0,
                "sale_price_currency_id": self.other_currency.id,
                "cost_price_currency_id": False,
            }
        )
        self.assertEqual(product.currency_id, self.other_currency)
        self.assertEqual(product.cost_currency_id, self.company_currency)
        self.assertEqual(product.sale_currency_name, self.other_currency.name)
        self.assertEqual(product.cost_currency_name, self.company_currency.name)

        product.write({"cost_price_currency_id": self.other_currency.id})
        self.assertEqual(product.currency_id, self.other_currency)
        self.assertEqual(product.cost_currency_id, self.other_currency)
        self.assertEqual(product.cost_currency_name, self.other_currency.name)

        product.write({"sale_price_currency_id": False})
        self.assertEqual(product.currency_id, self.company_currency)
        self.assertEqual(product.cost_currency_id, self.other_currency)
        self.assertEqual(product.sale_currency_name, self.company_currency.name)

    def test_changing_sale_currency_keeps_list_price(self):
        product = self.env["product.template"].create(
            {
                "name": "Sale currency",
                "list_price": 100.0,
                "standard_price": 40.0,
                "sale_price_currency_id": self.company_currency.id,
                "cost_price_currency_id": self.company_currency.id,
            }
        )
        product.write({"sale_price_currency_id": self.other_currency.id})
        self.assertAlmostEqual(product.list_price, 100.0, places=4)
        self.assertAlmostEqual(product.standard_price, 40.0, places=4)
        self.assertEqual(product.currency_id, self.other_currency)
        self.assertEqual(product.cost_currency_id, self.company_currency)

    def test_changing_cost_currency_keeps_standard_price(self):
        product = self.env["product.template"].create(
            {
                "name": "Cost currency",
                "list_price": 100.0,
                "standard_price": 40.0,
                "sale_price_currency_id": self.company_currency.id,
                "cost_price_currency_id": self.company_currency.id,
            }
        )
        product.write({"cost_price_currency_id": self.other_currency.id})
        self.assertAlmostEqual(product.standard_price, 40.0, places=4)
        self.assertAlmostEqual(product.list_price, 100.0, places=4)
        self.assertEqual(product.cost_currency_id, self.other_currency)
        self.assertEqual(product.currency_id, self.company_currency)

    def test_defaults_from_config_parameters(self):
        icp = self.env["ir.config_parameter"].sudo()
        icp.set_param(
            "product_currency.default_sale_price_currency_id",
            str(self.other_currency.id),
        )
        icp.set_param(
            "product_currency.default_cost_price_currency_id",
            False,
        )
        product = self.env["product.template"].create(
            {
                "name": "Default currencies",
            }
        )
        self.assertEqual(product.sale_price_currency_id, self.other_currency)
        self.assertEqual(product.currency_id, self.other_currency)
        self.assertFalse(product.cost_price_currency_id)
        self.assertEqual(product.cost_currency_id, self.company_currency)

    def test_cost_currency_cannot_change_with_movements(self):
        product = self.env["product.template"].create(
            {
                "name": "Product with movements",
                "list_price": 100.0,
                "standard_price": 40.0,
            }
        )
        with patch.object(
            type(product),
            "_product_currency_has_movements",
            return_value=True,
        ):
            with self.assertRaises(UserError):
                product.write({"cost_price_currency_id": self.other_currency.id})

    def test_sale_currency_can_change_with_movements(self):
        product = self.env["product.template"].create(
            {
                "name": "Product with sale currency",
                "list_price": 100.0,
                "standard_price": 40.0,
                "cost_price_currency_id": self.company_currency.id,
            }
        )
        with patch.object(
            type(product),
            "_product_currency_has_movements",
            return_value=True,
        ):
            product.write({"sale_price_currency_id": self.other_currency.id})
        self.assertEqual(product.sale_price_currency_id, self.other_currency)
        self.assertEqual(product.currency_id, self.other_currency)
        self.assertEqual(product.cost_price_currency_id, self.company_currency)
