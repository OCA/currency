# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.tests import Form, tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged("post_install", "-at_install")
class TestCurrencyRateInverse(AccountTestInvoicingCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.foreign_currency = cls.setup_other_currency(
            "EUR", rates=[("2016-01-01", 2.0), ("2024-02-01", 4.0)]
        )

    def _create_invoice(self, move_type="out_invoice"):
        return self.init_invoice(
            move_type,
            partner=self.partner_a,
            invoice_date="2024-01-10",
            currency=self.foreign_currency,
            amounts=[100.0],
            taxes=self.env["account.tax"],
        )

    def test_invoice_rates(self):
        invoice = self._create_invoice()
        self.assertAlmostEqual(invoice.invoice_currency_rate, 2.0)
        self.assertAlmostEqual(invoice.inverse_currency_rate, 0.5)

    def test_customer_invoice_inverse_rate_is_editable(self):
        invoice = self._create_invoice()
        invoice.inverse_currency_rate = 0.25
        self.assertAlmostEqual(invoice.invoice_currency_rate, 4.0)
        self.assertAlmostEqual(invoice.inverse_currency_rate, 0.25)

    def test_customer_invoice_inverse_rate_onchange(self):
        invoice = self._create_invoice()
        with Form(invoice) as form:
            form.inverse_currency_rate = 0.25
            self.assertAlmostEqual(form.invoice_currency_rate, 4.0)
        self.assertAlmostEqual(invoice.invoice_currency_rate, 4.0)

    def test_vendor_bill_inverse_rate_is_editable(self):
        bill = self._create_invoice(move_type="in_invoice")
        self.assertAlmostEqual(bill.invoice_currency_rate, 2.0)
        bill.invoice_currency_rate = 2.5
        self.assertAlmostEqual(bill.invoice_currency_rate, 2.5)
        self.assertAlmostEqual(bill.inverse_currency_rate, 0.4)
        bill.inverse_currency_rate = 0.25
        self.assertAlmostEqual(bill.invoice_currency_rate, 4.0)
        self.assertAlmostEqual(bill.inverse_currency_rate, 0.25)

    def test_inverse_rate_helpers(self):
        invoice = self._create_invoice()
        invoice.action_post()
        invoice._account_currency_apply_inverse_rate()
        self.assertAlmostEqual(invoice.invoice_currency_rate, 2.0)
        company_invoice = self.init_invoice(
            "out_invoice",
            partner=self.partner_a,
            invoice_date="2024-01-10",
            currency=self.env.company.currency_id,
            amounts=[100.0],
            taxes=self.env["account.tax"],
        )
        company_invoice._account_currency_apply_inverse_rate()
        empty_move = self.env["account.move"].new({})
        empty_move._compute_inverse_currency_rate()
