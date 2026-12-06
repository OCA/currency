# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo.exceptions import ValidationError
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestCurrencyRateTooltip(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.company_currency = cls.company.currency_id
        cls.env["res.currency"].search([]).write(
            {
                "show_in_rates_list": False,
                "show_in_systray": False,
            }
        )
        cls.currency_a = cls.env["res.currency"].create(
            {
                "name": "XAA",
                "symbol": "A",
                "rounding": 0.01,
                "show_in_rates_list": True,
                "show_in_systray": True,
            }
        )
        cls.currency_b = cls.env["res.currency"].create(
            {
                "name": "XBB",
                "symbol": "B",
                "rounding": 0.01,
                "show_in_rates_list": False,
            }
        )
        cls.inactive_currency = cls.env["res.currency"].create(
            {
                "name": "XCC",
                "symbol": "C",
                "rounding": 0.01,
                "active": False,
                "show_in_rates_list": True,
            }
        )
        for currency, rate in ((cls.currency_a, 2.0), (cls.currency_b, 3.0)):
            cls.env["res.currency.rate"].create(
                {
                    "currency_id": currency.id,
                    "name": "2024-01-01",
                    "rate": rate,
                    "company_id": cls.company.id,
                }
            )

    def test_get_exchange_rates(self):
        result = self.env["res.currency"].get_exchange_rates()

        self.assertEqual(result["company_currency"], self.company_currency.name)
        self.assertEqual(result["rate_precision"], 6)
        rates = {rate["name"]: rate for rate in result["rates"]}
        self.assertIn(self.currency_a.name, rates)
        self.assertNotIn(self.currency_b.name, rates)
        self.assertNotIn(self.inactive_currency.name, rates)
        self.assertNotIn(self.company_currency.name, rates)
        self.assertEqual(rates[self.currency_a.name]["rate"], 0.5)

        self.assertEqual(result["featured"]["name"], self.currency_a.name)
        self.assertEqual(result["featured"]["rate"], 0.5)
        self.assertEqual(
            result["featured"]["company_currency_symbol"],
            self.company_currency.symbol,
        )

    def test_rate_uses_rate_precision(self):
        self.currency_b.write(
            {
                "show_in_rates_list": True,
            }
        )
        result = self.env["res.currency"].get_exchange_rates()
        rates = {rate["name"]: rate for rate in result["rates"]}
        self.assertEqual(rates[self.currency_b.name]["rate"], 0.333333)

    def test_rate_precision_is_not_currency_amount_precision(self):
        currency = self.env["res.currency"].create(
            {
                "name": "XFF",
                "symbol": "F",
                "rounding": 1.0,
                "show_in_rates_list": True,
            }
        )
        self.env["res.currency.rate"].create(
            {
                "currency_id": currency.id,
                "name": "2024-01-01",
                "rate": 7.0,
                "company_id": self.company.id,
            }
        )
        result = self.env["res.currency"].get_exchange_rates()
        rates = {rate["name"]: rate for rate in result["rates"]}
        self.assertEqual(currency.decimal_places, 0)
        self.assertEqual(rates[currency.name]["rate"], 0.142857)

    def test_only_one_systray_currency(self):
        with self.assertRaises(ValidationError):
            self.currency_b.write({"show_in_systray": True})
        with self.assertRaises(ValidationError):
            self.env["res.currency"].create(
                {
                    "name": "XDD",
                    "symbol": "D",
                    "show_in_systray": True,
                }
            )

    def test_same_systray_currency_write_is_allowed(self):
        self.currency_a.write({"show_in_systray": True})
        self.assertTrue(self.currency_a.show_in_systray)

    def test_defaults(self):
        currency = self.env["res.currency"].create(
            {
                "name": "XEE",
                "symbol": "E",
            }
        )
        self.assertTrue(currency.show_in_rates_list)
        self.assertFalse(currency.show_in_systray)

    def test_systray_currency_can_be_hidden_from_list(self):
        self.currency_a.write({"show_in_rates_list": False})
        result = self.env["res.currency"].get_exchange_rates()
        self.assertFalse(result["rates"])
        self.assertEqual(result["featured"]["name"], self.currency_a.name)

    def test_no_active_rates(self):
        self.currency_a.write(
            {
                "show_in_rates_list": False,
                "show_in_systray": False,
            }
        )
        result = self.env["res.currency"].get_exchange_rates()
        self.assertFalse(result["rates"])
        self.assertFalse(result["featured"])
