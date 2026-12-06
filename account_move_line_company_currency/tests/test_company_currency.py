# Part of Odoo. See LICENSE file for full copyright and licensing details.

from types import SimpleNamespace

from odoo import fields
from odoo.tests import Form, tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.addons.account_move_line_company_currency.models.view_labels import (
    apply_company_currency_labels,
)

# Fractional document rate used by fractional and multi-product cases.
FRACTIONAL_RATE = 0.0011283789448551056


@tagged("post_install", "-at_install")
class TestCompanyCurrency(AccountTestInvoicingCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.company.write(
            {
                "account_sale_tax_id": False,
                "account_purchase_tax_id": False,
            }
        )
        cls.foreign_currency = cls.setup_other_currency(
            "EUR", rates=[("2016-01-01", 2.0), ("2024-02-01", 4.0)]
        )
        sale_price_group = cls.env.ref(
            "pba_sale_price_group.group_pba_edit_sale_price",
            raise_if_not_found=False,
        )
        if sale_price_group:
            cls.env.user.write({"group_ids": [(4, sale_price_group.id)]})

    def _create_invoice(self, move_type="out_invoice", invoice_date="2024-01-10"):
        return self.init_invoice(
            move_type,
            partner=self.partner_a,
            invoice_date=invoice_date,
            currency=self.foreign_currency,
            amounts=[100.0],
            taxes=self.env["account.tax"],
        )

    def test_vendor_bill_rate_change_updates_company_amounts(self):
        bill = self._create_invoice(move_type="in_invoice")
        line = bill.invoice_line_ids
        bill.invoice_currency_rate = 2.5
        self.assertAlmostEqual(line.price_subtotal_currency, 40.0)
        self.assertAlmostEqual(abs(line.balance), 40.0)
        bill.invoice_currency_rate = 4.0
        self.assertAlmostEqual(line.price_subtotal_currency, 25.0)
        self.assertAlmostEqual(abs(line.balance), 25.0)

    def test_company_amount_rate_helpers(self):
        invoice = self._create_invoice()
        self.assertAlmostEqual(
            invoice._account_currency_company_price_unit_from_foreign_unit(
                10.0, rate=0.0
            ),
            0.0,
        )
        self.assertTrue(invoice._account_currency_reapply_rate_from_prices())
        company_invoice = self._create_company_invoice()
        self.assertFalse(company_invoice._account_currency_reapply_rate_from_prices())

    def test_company_currency_line_amounts(self):
        invoice = self._create_invoice()
        line = invoice.invoice_line_ids
        self.assertAlmostEqual(line.price_subtotal_currency, 50.0)
        self.assertAlmostEqual(line.price_total_currency, 50.0)
        self.assertAlmostEqual(line.price_unit_company_currency, 50.0)

    def test_company_currency_uses_native_subtotal(self):
        invoice = self.env["account.move"].create(
            {
                "move_type": "out_invoice",
                "partner_id": self.partner_a.id,
                "invoice_date": "2024-01-10",
                "currency_id": self.foreign_currency.id,
                "invoice_line_ids": [
                    (
                        0,
                        0,
                        {
                            "name": "Fractional unit price",
                            "quantity": 32.0,
                            "price_unit": 4.473315,
                            "tax_ids": [(6, 0, [])],
                        },
                    )
                ],
            }
        )
        line = invoice.invoice_line_ids
        company_currency = self.env.company.currency_id
        expected_unit = company_currency._account_currency_round_price(4.473315 / 2)
        expected_subtotal = company_currency.round(expected_unit * 32)
        self.assertAlmostEqual(invoice.invoice_currency_rate, 2.0)
        self.assertAlmostEqual(line.price_subtotal, 143.15)
        self.assertAlmostEqual(
            line.price_subtotal_currency, expected_subtotal, places=2
        )
        self.assertAlmostEqual(line.price_total_currency, expected_subtotal, places=2)
        self.assertAlmostEqual(abs(line.balance), expected_subtotal, places=2)
        self.assertAlmostEqual(abs(line.amount_currency), 143.15, places=2)
        self.assertAlmostEqual(
            line.price_unit_company_currency, expected_unit, places=4
        )
        invoice.action_post()
        self.assertAlmostEqual(abs(line.balance), expected_subtotal, places=2)
        self.assertAlmostEqual(abs(line.amount_currency), 143.15, places=2)
        self.assertAlmostEqual(
            line.price_subtotal_currency, expected_subtotal, places=2
        )

    def test_company_unit_price_uses_price_precision(self):
        company_currency = self.env.company.currency_id
        if company_currency._account_currency_price_precision() is None:
            self.skipTest("company unit price precision bridge is not installed")
        company_currency.price_precision = 4
        invoice = self.env["account.move"].create(
            {
                "move_type": "out_invoice",
                "partner_id": self.partner_a.id,
                "invoice_date": "2024-01-10",
                "currency_id": self.foreign_currency.id,
                "invoice_line_ids": [
                    (
                        0,
                        0,
                        {
                            "name": "Currency precision",
                            "quantity": 32.0,
                            "price_unit": 4.473315,
                            "tax_ids": [(6, 0, [])],
                        },
                    )
                ],
            }
        )
        line = invoice.invoice_line_ids
        self.assertAlmostEqual(line.price_unit_company_currency, 2.2367, places=4)
        self.assertAlmostEqual(line.price_subtotal_currency, 71.57, places=2)
        self.assertAlmostEqual(line.price_total_currency, 71.57, places=2)

    def test_company_currency_price_unit_ignores_discount(self):
        # Vendor bill: customer invoices may forbid per-line discount in this DB.
        invoice = self._create_invoice(move_type="in_invoice")
        line = invoice.invoice_line_ids
        line.discount = 10.0
        self.assertAlmostEqual(line.price_subtotal_currency, 45.0)
        self.assertAlmostEqual(line.price_unit_company_currency, 50.0)
        self.assertAlmostEqual(line.price_total_currency, 45.0)

    def test_company_currency_subtotal_updates_before_save(self):
        invoice = self._create_invoice()
        with Form(invoice) as move_form:
            with move_form.invoice_line_ids.edit(0) as line_form:
                line_form.price_unit = 300.0
                self.assertAlmostEqual(line_form.price_subtotal_currency, 150.0)
                self.assertAlmostEqual(line_form.price_total_currency, 150.0)
                self.assertFalse(line_form.manually_price_subtotal_currency)
        line = invoice.invoice_line_ids
        self.assertAlmostEqual(line.price_subtotal_currency, 150.0)
        self.assertAlmostEqual(line.price_total_currency, 150.0)
        self.assertAlmostEqual(abs(line.balance), 150.0)
        self.assertFalse(line.manually_price_subtotal_currency)

    def test_posted_manual_rate_does_not_rewrite_balance(self):
        bill = self._create_invoice(move_type="in_invoice")
        line = bill.invoice_line_ids
        line.write(
            {
                "price_subtotal_currency": 40.0,
                "manually_price_subtotal_currency": True,
            }
        )
        bill.action_post()
        stored_balance = line.balance
        self.env.cr.execute(
            "UPDATE account_move_line SET balance = %s WHERE id = %s",
            (stored_balance + 15.0, line.id),
        )
        line.invalidate_recordset()
        self.assertAlmostEqual(line.currency_rate, 2.5)
        self.assertAlmostEqual(line.balance, stored_balance + 15.0)

    def test_manual_company_currency_subtotal(self):
        invoice = self._create_invoice()
        line = invoice.invoice_line_ids
        line.write(
            {
                "price_subtotal_currency": 40.0,
                "manually_price_subtotal_currency": True,
            }
        )
        self.assertAlmostEqual(line.currency_rate, 2.5)
        self.assertAlmostEqual(abs(line.balance), 40.0)
        self.assertAlmostEqual(line.price_total_currency, 40.0)
        self.assertTrue(line.warning_rate_difference)
        self.assertTrue(line.has_rate_difference)
        self.assertTrue(invoice.lines_with_rate_difference)

        line.reset_price_subtotal_currency()
        self.assertFalse(line.manually_price_subtotal_currency)
        self.assertAlmostEqual(line.currency_rate, 2.0)
        self.assertAlmostEqual(line.price_subtotal_currency, 50.0)
        self.assertAlmostEqual(line.price_total_currency, 50.0)
        self.assertFalse(line.warning_rate_difference)
        self.assertFalse(invoice.lines_with_rate_difference)

    def test_company_currency_subtotal_typed_in_form_is_manual(self):
        invoice = self._create_invoice()
        with Form(invoice) as move_form:
            with move_form.invoice_line_ids.edit(0) as line_form:
                line_form.price_subtotal_currency = 40.0
                self.assertTrue(line_form.manually_price_subtotal_currency)
        line = invoice.invoice_line_ids
        self.assertAlmostEqual(line.price_subtotal_currency, 40.0)
        self.assertAlmostEqual(line.currency_rate, 2.5)
        self.assertAlmostEqual(abs(line.balance), 40.0)

    def test_company_currency_total_typed_in_form_is_manual(self):
        tax = self._sale_percent_tax(16)
        invoice = self.env["account.move"].create(
            {
                "move_type": "out_invoice",
                "partner_id": self.partner_a.id,
                "invoice_date": "2024-01-10",
                "currency_id": self.foreign_currency.id,
                "invoice_line_ids": [
                    (
                        0,
                        0,
                        {
                            "name": "Taxed",
                            "quantity": 1.0,
                            "price_unit": 100.0,
                            "tax_ids": [(6, 0, tax.ids)],
                        },
                    )
                ],
            }
        )
        line = invoice.invoice_line_ids
        self.assertAlmostEqual(line.price_subtotal, 100.0)
        self.assertAlmostEqual(line.price_total, 116.0)
        self.assertAlmostEqual(line.price_subtotal_currency, 50.0)
        self.assertAlmostEqual(line.price_total_currency, 58.0)

        with Form(invoice) as move_form:
            with move_form.invoice_line_ids.edit(0) as line_form:
                line_form.price_total_currency = 46.4
                self.assertTrue(line_form.manually_price_subtotal_currency)
                self.assertAlmostEqual(line_form.price_subtotal_currency, 40.0)
        line = invoice.invoice_line_ids
        self.assertAlmostEqual(line.price_total_currency, 46.4)
        self.assertAlmostEqual(line.price_subtotal_currency, 40.0)
        self.assertAlmostEqual(line.currency_rate, 2.5)
        self.assertAlmostEqual(abs(line.balance), 40.0)

    def test_manual_subtotal_on_zero_amount_line_keeps_invoice_rate(self):
        invoice = self.env["account.move"].create(
            {
                "move_type": "in_invoice",
                "partner_id": self.partner_a.id,
                "invoice_date": "2024-01-10",
                "currency_id": self.foreign_currency.id,
                "invoice_line_ids": [
                    (
                        0,
                        0,
                        {
                            "name": "Zero quantity",
                            "quantity": 0.0,
                            "price_unit": 100.0,
                            "tax_ids": [(6, 0, [])],
                            "price_subtotal_currency": 40.0,
                            "manually_price_subtotal_currency": True,
                        },
                    )
                ],
            }
        )
        line = invoice.invoice_line_ids
        self.assertAlmostEqual(line.currency_rate, 2.0)
        self.assertFalse(line.warning_rate_difference)
        line.write({"quantity": 1.0})
        self.assertAlmostEqual(line.currency_rate, 2.5)
        self.assertAlmostEqual(abs(line.balance), 40.0)

    def test_tax_totals_in_company_currency(self):
        invoice = self._create_invoice()
        self.assertTrue(invoice.tax_totals["display_in_company_currency"])
        self.assertEqual(
            invoice.tax_totals["company_currency_id"],
            invoice.company_currency_id.id,
        )

    def test_vendor_bill_company_unit_price_is_editable(self):
        bill = self._create_invoice(move_type="in_invoice")
        line = bill.invoice_line_ids
        self.assertAlmostEqual(line.price_unit, 100.0)
        self.assertAlmostEqual(line.price_unit_company_currency, 50.0)
        # Onchange: amounts are visible before saving.
        line.price_unit_company_currency = 60.0
        line._onchange_price_unit_company_currency()
        self.assertAlmostEqual(line.price_unit_company_currency, 60.0)
        self.assertAlmostEqual(line.price_subtotal_currency, 60.0)
        self.assertAlmostEqual(line.price_total_currency, 60.0)
        self.assertTrue(line.manually_price_subtotal_currency)
        self.assertTrue(line.manually_price_unit_company_currency)
        line.write({"price_unit_company_currency": 60.0})
        self.assertAlmostEqual(line.price_unit_company_currency, 60.0)
        self.assertAlmostEqual(line.price_subtotal_currency, 60.0)
        self.assertAlmostEqual(line.price_total_currency, 60.0)
        self.assertAlmostEqual(abs(line.balance), 60.0)
        self.assertTrue(line.manually_price_subtotal_currency)
        self.assertAlmostEqual(line.price_unit, 100.0)
        self.assertAlmostEqual(bill.invoice_currency_rate, 2.0)
        line.reset_price_subtotal_currency()
        self.assertAlmostEqual(line.price_unit_company_currency, 50.0)
        self.assertAlmostEqual(line.price_subtotal_currency, 50.0)

    def test_vendor_bill_company_unit_price_keeps_small_change(self):
        bill = self._create_invoice(move_type="in_invoice")
        line = bill.invoice_line_ids
        self.assertAlmostEqual(line.price_unit_company_currency, 50.0)
        with Form(bill) as bill_form:
            with bill_form.invoice_line_ids.edit(0) as line_form:
                line_form.price_unit_company_currency = 51.0
                self.assertAlmostEqual(line_form.price_unit_company_currency, 51.0)
                self.assertAlmostEqual(line_form.price_subtotal_currency, 51.0)
                self.assertAlmostEqual(line_form.price_total_currency, 51.0)
        line = bill.invoice_line_ids
        self.assertAlmostEqual(line.price_unit_company_currency, 51.0)
        self.assertAlmostEqual(line.price_subtotal_currency, 51.0)
        self.assertAlmostEqual(abs(line.balance), 51.0)
        self.assertAlmostEqual(bill.tax_totals["base_amount"], 51.0)
        self.assertAlmostEqual(bill.tax_totals["total_amount"], 51.0)
        self.assertAlmostEqual(abs(bill.amount_total_signed), 51.0)

    def test_vendor_bill_company_unit_price_included_tax(self):
        tax = self._included_percent_tax(16)
        bill = self._create_invoice(move_type="in_invoice")
        line = bill.invoice_line_ids
        line.write({"tax_ids": [(6, 0, tax.ids)]})
        line.price_unit_company_currency = 58.0
        line._onchange_price_unit_company_currency()
        self.assertAlmostEqual(line.price_subtotal_currency, 50.0)
        self.assertAlmostEqual(line.price_total_currency, 58.0)
        line.write({"price_unit_company_currency": 58.0})
        self.assertAlmostEqual(line.price_subtotal_currency, 50.0)
        self.assertAlmostEqual(line.price_total_currency, 58.0)
        self.assertAlmostEqual(bill.tax_totals["base_amount"], 50.0)
        # Pending: with an included tax and a manual unit price, the widget's
        # company total/tax still uses the document rate (56.9 vs 58).
        # Line amounts (50/58) are correct.

    def test_refund_company_amounts_follow_document_rate(self):
        invoice = self._create_invoice()
        invoice.action_post()
        refund = invoice._reverse_moves(
            default_values_list=[{"invoice_date": fields.Date.to_date("2024-02-10")}]
        )
        line = refund.invoice_line_ids
        company = self.env.company.currency_id
        expected_base = company.round(100.0 / refund.invoice_currency_rate)
        self.assertAlmostEqual(line.price_subtotal_currency, expected_base, places=2)
        self.assertAlmostEqual(abs(line.balance), expected_base, places=2)
        self.assertAlmostEqual(refund.amount_total_signed, -expected_base, places=2)

    def test_refund_wizard_keeps_origin_rate(self):
        invoice = self._create_invoice()
        invoice.action_post()
        wizard = (
            self.env["account.move.reversal"]
            .with_context(
                active_model="account.move",
                active_ids=invoice.ids,
                active_id=invoice.id,
            )
            .create(
                {
                    "move_ids": [(6, 0, invoice.ids)],
                    "journal_id": invoice.journal_id.id,
                    "reason": "test",
                }
            )
        )
        action = wizard.refund_moves()
        refund = self.env["account.move"].browse(action["res_id"])
        self.assertAlmostEqual(
            refund.invoice_currency_rate, invoice.invoice_currency_rate
        )
        line = refund.invoice_line_ids
        self.assertAlmostEqual(line.price_subtotal_currency, 50.0)
        self.assertAlmostEqual(abs(line.balance), 50.0)

    def test_refund_company_balance_matches_origin_rounding(self):
        currency = self.env["res.currency"].create(
            {"name": "XRR", "symbol": "R", "rounding": 0.01, "active": True}
        )
        self.env["res.currency.rate"].create(
            {
                "currency_id": currency.id,
                "name": "2016-01-01",
                "rate": 1.0 / 832.0,
                "company_id": self.env.company.id,
            }
        )
        invoice = self.env["account.move"].create(
            {
                "move_type": "out_invoice",
                "partner_id": self.partner_a.id,
                "invoice_date": "2024-01-10",
                "currency_id": currency.id,
                "invoice_line_ids": [
                    (
                        0,
                        0,
                        {
                            "name": "Fractional",
                            "quantity": 1.23,
                            "price_unit": 2.34,
                            "tax_ids": [(6, 0, [])],
                        },
                    )
                ],
            }
        )
        invoice.action_post()
        wizard = (
            self.env["account.move.reversal"]
            .with_context(
                active_model="account.move",
                active_ids=invoice.ids,
                active_id=invoice.id,
            )
            .create(
                {
                    "move_ids": [(6, 0, invoice.ids)],
                    "journal_id": invoice.journal_id.id,
                }
            )
        )
        refund = self.env["account.move"].browse(wizard.refund_moves()["res_id"])
        invoice_line = invoice.invoice_line_ids
        refund_line = refund.invoice_line_ids
        self.assertAlmostEqual(
            refund_line.price_subtotal_currency,
            invoice_line.price_subtotal_currency,
            places=2,
        )
        self.assertAlmostEqual(refund_line.balance, -invoice_line.balance, places=2)
        self.assertAlmostEqual(
            refund.amount_total_signed, -invoice.amount_total_signed, places=2
        )

    def test_partial_refund_quantity_scales_company_amount(self):
        """Lowering the credited quantity must scale company amounts and not go red.

        The form save resends the previous company total. That leftover is not
        a manual rate.
        """
        tax = self._sale_percent_tax(16)
        invoice = self.env["account.move"].create(
            {
                "move_type": "out_invoice",
                "partner_id": self.partner_a.id,
                "invoice_date": "2024-01-10",
                "currency_id": self.foreign_currency.id,
                "invoice_line_ids": [
                    (
                        0,
                        0,
                        {
                            "name": "Bebida de Aloe sabor Coco",
                            "quantity": 3.0,
                            "price_unit": 40.0,
                            "discount": 8.0,
                            "tax_ids": [(6, 0, tax.ids)],
                        },
                    )
                ],
            }
        )
        invoice.action_post()
        refund = invoice._reverse_moves(
            default_values_list=[{"invoice_date": fields.Date.to_date("2024-01-10")}]
        )
        origin = invoice.invoice_line_ids
        line = refund.invoice_line_ids
        stale_subtotal = line.price_subtotal_currency
        stale_total = line.price_total_currency
        self.assertAlmostEqual(stale_subtotal, origin.price_subtotal_currency)
        line.write(
            {
                "quantity": 1.0,
                "price_subtotal_currency": stale_subtotal,
                "price_total_currency": stale_total,
            }
        )
        company = line.company_currency_id
        expected_base = company.round(abs(origin.balance) / 3.0)
        self.assertAlmostEqual(line.price_subtotal, 36.80, places=2)
        self.assertFalse(line.manually_price_subtotal_currency)
        self.assertFalse(line.warning_rate_difference)
        self.assertAlmostEqual(line.price_subtotal_currency, expected_base, places=2)
        self.assertAlmostEqual(abs(line.balance), expected_base, places=2)
        self.assertLess(line.price_total_currency, stale_total)
        with Form(refund) as refund_form:
            with refund_form.invoice_line_ids.edit(0) as line_form:
                line_form.quantity = 2
                self.assertFalse(line_form.warning_rate_difference)
                self.assertFalse(line_form.manually_price_subtotal_currency)
                self.assertAlmostEqual(
                    line_form.price_subtotal_currency,
                    company.round(abs(origin.balance) * 2.0 / 3.0),
                    places=2,
                )
        line = refund.invoice_line_ids
        self.assertFalse(line.warning_rate_difference)
        self.assertAlmostEqual(
            line.price_subtotal_currency,
            company.round(abs(origin.balance) * 2.0 / 3.0),
            places=2,
        )
        self.assertAlmostEqual(
            abs(line.balance),
            company.round(abs(origin.balance) * 2.0 / 3.0),
            places=2,
        )

    def _sale_percent_tax(self, amount, **kwargs):
        country = self.env.company.account_fiscal_country_id
        tax_group = self.env["account.tax.group"].create(
            {
                "name": "Test IVA",
                "company_id": self.env.company.id,
                "country_id": country.id,
            }
        )
        return self.percent_tax(
            amount,
            type_tax_use=kwargs.pop("type_tax_use", "sale"),
            tax_group_id=tax_group.id,
            country_id=country.id,
            **kwargs,
        )

    def _create_foreign_taxed_invoice(self, currency, tax):
        return self.env["account.move"].create(
            {
                "move_type": "out_invoice",
                "partner_id": self.partner_a.id,
                "invoice_date": "2026-10-20",
                "date": "2026-10-20",
                "currency_id": currency.id,
                "invoice_line_ids": [
                    (
                        0,
                        0,
                        {
                            "name": "Line A",
                            "quantity": 1.0,
                            "price_unit": 8.29,
                            "tax_ids": [(6, 0, tax.ids)],
                        },
                    ),
                    (
                        0,
                        0,
                        {
                            "name": "Line B",
                            "quantity": 1.0,
                            "price_unit": 8.86,
                            "tax_ids": [(6, 0, tax.ids)],
                        },
                    ),
                ],
            }
        )

    def test_foreign_tax_company_amounts_are_native(self):
        # Document rate on 2026-10-20 is 4.0 (setup_other_currency).
        # Line A: 8.29 → company 2.07, total 2.40 (2.07 + round(2.07*16%)).
        # Line B: 8.86 → company 2.22, total 2.58.
        tax = self._sale_percent_tax(16)
        invoice = self._create_foreign_taxed_invoice(self.foreign_currency, tax)
        self.assertAlmostEqual(invoice.invoice_currency_rate, 4.0)
        by_name = {line.name: line for line in invoice.invoice_line_ids}
        line_a = by_name["Line A"]
        line_b = by_name["Line B"]
        self.assertFalse(line_a.manually_price_subtotal_currency)
        self.assertFalse(line_b.manually_price_subtotal_currency)
        self.assertAlmostEqual(line_a.currency_rate, 4.0, places=6)
        self.assertAlmostEqual(line_b.currency_rate, 4.0, places=6)
        self.assertAlmostEqual(line_a.price_subtotal_currency, 2.07, places=2)
        self.assertAlmostEqual(line_a.price_total_currency, 2.40, places=2)
        self.assertAlmostEqual(line_b.price_subtotal_currency, 2.22, places=2)
        self.assertAlmostEqual(line_b.price_total_currency, 2.58, places=2)
        self.assertAlmostEqual(abs(invoice.amount_untaxed_signed), 4.29, places=2)

        invoice.action_post()
        self.assertAlmostEqual(line_a.price_subtotal_currency, 2.07, places=2)
        self.assertAlmostEqual(line_a.price_total_currency, 2.40, places=2)
        self.assertAlmostEqual(line_b.price_subtotal_currency, 2.22, places=2)
        self.assertAlmostEqual(line_b.price_total_currency, 2.58, places=2)
        self.assertAlmostEqual(abs(line_a.balance), 2.07, places=2)
        self.assertAlmostEqual(abs(line_b.balance), 2.22, places=2)
        self.assertAlmostEqual(abs(invoice.amount_untaxed_signed), 4.29, places=2)
        # Without account_invoice_show_currency_rate, posted lines keep the
        # document rate (balances already reflect per-line rounding).
        self.assertAlmostEqual(line_a.currency_rate, 4.0, places=6)
        self.assertAlmostEqual(line_b.currency_rate, 4.0, places=6)
        self.assertAlmostEqual(
            abs(line_a.amount_currency) / abs(line_a.balance),
            4.004830917874396,
            places=6,
        )
        self.assertAlmostEqual(
            abs(line_b.amount_currency) / abs(line_b.balance),
            3.990990990990991,
            places=6,
        )

    def _company_base_from_foreign_unit(self, price_unit, quantity=1.0, discount=0.0):
        """Expected company-currency base under the rounded foreign unit price."""
        company_currency = self.env.company.currency_id
        company_pu = company_currency._account_currency_round_price(
            price_unit / FRACTIONAL_RATE
        )
        return self.env.company.currency_id.round(
            company_pu * quantity * (1.0 - discount / 100.0)
        )

    def test_fractional_foreign_unit_matches_machine_bs_tax(self):
        """Many document-currency decimals: use round(unit / rate) then qty.

        The journal and a company-currency document share the same company
        unit, so both show the same company amounts.
        """
        self.env.company.tax_calculation_rounding_method = "round_globally"
        tax = self._sale_percent_tax(16)
        currency = self.setup_other_currency(
            "EUR",
            rates=[("2026-10-01", FRACTIONAL_RATE)],
        )
        self.assertNotEqual(currency, self.env.company.currency_id)
        invoice = self.env["account.move"].create(
            {
                "move_type": "out_invoice",
                "partner_id": self.partner_a.id,
                "invoice_date": "2026-10-23",
                "date": "2026-10-23",
                "currency_id": currency.id,
                "invoice_line_ids": [
                    (
                        0,
                        0,
                        {
                            "name": "Fractional foreign unit",
                            "quantity": 1.0,
                            "price_unit": 1.43234234,
                            "tax_ids": [(6, 0, tax.ids)],
                        },
                    )
                ],
            }
        )
        line = invoice.invoice_line_ids
        expected_base = self._company_base_from_foreign_unit(1.43234234)
        expected_tax = self.env.company.currency_id.round(expected_base * 0.16)
        expected_total = self.env.company.currency_id.round(
            expected_base + expected_tax
        )
        self.assertAlmostEqual(line.price_subtotal, 1.43, places=2)
        self.assertAlmostEqual(
            invoice.invoice_currency_rate, FRACTIONAL_RATE, places=12
        )
        self.assertAlmostEqual(line.price_subtotal_currency, expected_base, places=2)
        self.assertAlmostEqual(line.price_total_currency, expected_total, places=2)
        self.assertAlmostEqual(
            line.price_unit_company_currency, expected_base, places=2
        )
        self.assertAlmostEqual(abs(line.balance), expected_base, places=2)
        self.assertAlmostEqual(
            abs(invoice.amount_untaxed_signed), expected_base, places=2
        )
        self.assertAlmostEqual(abs(invoice.amount_tax_signed), expected_tax, delta=0.02)
        self.assertAlmostEqual(
            abs(invoice.amount_total_signed), expected_total, delta=0.02
        )

        invoice.action_post()
        self.assertAlmostEqual(abs(line.balance), expected_base, places=2)
        self.assertAlmostEqual(line.price_subtotal_currency, expected_base, places=2)
        self.assertAlmostEqual(line.price_total_currency, expected_total, places=2)
        self.assertAlmostEqual(abs(invoice.amount_tax_signed), expected_tax, delta=0.02)
        self.assertAlmostEqual(
            abs(invoice.amount_total_signed), expected_total, delta=0.02
        )

    def _fractional_currency(self):
        self.env.company.tax_calculation_rounding_method = "round_globally"
        currency = self.setup_other_currency(
            "EUR",
            rates=[("2026-10-01", FRACTIONAL_RATE)],
        )
        self.assertNotEqual(currency, self.env.company.currency_id)
        return currency

    def _create_fractional_multi_tax_invoice(self, currency, line_specs):
        invoice_lines = []
        for spec in line_specs:
            invoice_lines.append(
                (
                    0,
                    0,
                    {
                        "name": spec["name"],
                        "quantity": spec.get("quantity", 1.0),
                        "price_unit": spec["price_unit"],
                        "discount": spec.get("discount", 0.0),
                        "tax_ids": [(6, 0, spec["tax"].ids)] if spec.get("tax") else [],
                    },
                )
            )
        return self.env["account.move"].create(
            {
                "move_type": "out_invoice",
                "partner_id": self.partner_a.id,
                "invoice_date": "2026-10-23",
                "date": "2026-10-23",
                "currency_id": currency.id,
                "invoice_line_ids": invoice_lines,
            }
        )

    def _assert_lines_fixed_company_base(self, invoice, line_specs):
        product_lines = invoice.invoice_line_ids.filtered(
            lambda line: line.display_type == "product"
        )
        self.assertEqual(len(product_lines), len(line_specs))
        self.assertAlmostEqual(
            invoice.invoice_currency_rate, FRACTIONAL_RATE, places=12
        )
        company = self.env.company.currency_id
        expected_bases = []
        for line, spec in zip(product_lines, line_specs, strict=True):
            self.assertEqual(line.name, spec["name"])
            self.assertAlmostEqual(line.price_subtotal, spec["foreign"], places=2)
            expected_base = self._company_base_from_foreign_unit(
                spec["price_unit"],
                quantity=spec.get("quantity", 1.0),
                discount=spec.get("discount", 0.0),
            )
            expected_bases.append(expected_base)
            self.assertAlmostEqual(
                line.price_subtotal_currency, expected_base, places=2
            )
            self.assertAlmostEqual(abs(line.balance), expected_base, delta=0.02)
        self.assertAlmostEqual(
            company.round(sum(product_lines.mapped("price_subtotal_currency"))),
            company.round(sum(expected_bases)),
            places=2,
        )

    def test_multi_product_same_tax_fractional_units(self):
        """Several lines @16% with fractional units follow rounded company units."""
        currency = self._fractional_currency()
        tax16 = self._sale_percent_tax(16)
        specs = [
            {
                "name": "Panel A",
                "price_unit": 1.43234234,
                "quantity": 1.0,
                "tax": tax16,
                "foreign": 1.43,
            },
            {
                "name": "Panel B",
                "price_unit": 2.55555555,
                "quantity": 3.0,
                "tax": tax16,
                "foreign": 7.67,
            },
            {
                "name": "Panel C",
                "price_unit": 10.99999999,
                "quantity": 2.0,
                "tax": tax16,
                "foreign": 22.0,
            },
        ]
        invoice = self._create_fractional_multi_tax_invoice(currency, specs)
        self._assert_lines_fixed_company_base(invoice, specs)
        company = self.env.company.currency_id
        expected_untaxed = company.round(
            sum(
                self._company_base_from_foreign_unit(
                    spec["price_unit"],
                    quantity=spec.get("quantity", 1.0),
                    discount=spec.get("discount", 0.0),
                )
                for spec in specs
            )
        )
        expected_tax = company.round(expected_untaxed * 0.16)
        expected_total = company.round(expected_untaxed + expected_tax)
        self.assertAlmostEqual(
            abs(invoice.amount_untaxed_signed), expected_untaxed, delta=0.02
        )
        self.assertAlmostEqual(abs(invoice.amount_tax_signed), expected_tax, delta=0.02)
        self.assertAlmostEqual(
            abs(invoice.amount_total_signed), expected_total, delta=0.02
        )
        invoice.action_post()
        self.assertAlmostEqual(
            abs(invoice.amount_untaxed_signed), expected_untaxed, delta=0.02
        )
        self.assertAlmostEqual(abs(invoice.amount_tax_signed), expected_tax, delta=0.02)
        self.assertAlmostEqual(
            abs(invoice.amount_total_signed), expected_total, delta=0.02
        )

    def test_multi_product_mixed_tax_rates_fractional_units(self):
        """Lines with 16%, 8% and exempt keep per-line company base and taxes."""
        currency = self._fractional_currency()
        tax16 = self._sale_percent_tax(16)
        tax8 = self._sale_percent_tax(8)
        tax0 = self._sale_percent_tax(0)
        specs = [
            {
                "name": "IVA 16",
                "price_unit": 1.43234234,
                "quantity": 1.0,
                "tax": tax16,
                "foreign": 1.43,
            },
            {
                "name": "IVA 8",
                "price_unit": 5.67890123,
                "quantity": 2.0,
                "tax": tax8,
                "foreign": 11.36,
            },
            {
                "name": "Exento",
                "price_unit": 3.14159265,
                "quantity": 4.0,
                "tax": tax0,
                "foreign": 12.57,
            },
            {
                "name": "IVA 16 qty",
                "price_unit": 0.99999999,
                "quantity": 7.0,
                "tax": tax16,
                "foreign": 7.0,
            },
        ]
        invoice = self._create_fractional_multi_tax_invoice(currency, specs)
        self._assert_lines_fixed_company_base(invoice, specs)
        company = self.env.company.currency_id
        product_lines = invoice.invoice_line_ids.filtered(
            lambda line: line.display_type == "product"
        )
        base_by_rate = {16.0: 0.0, 8.0: 0.0, 0.0: 0.0}
        for line, spec in zip(product_lines, specs, strict=True):
            base_by_rate[spec["tax"].amount] = company.round(
                base_by_rate[spec["tax"].amount] + line.price_subtotal_currency
            )
        expected_untaxed = company.round(
            sum(product_lines.mapped("price_subtotal_currency"))
        )
        expected_tax16 = company.round(base_by_rate[16.0] * 0.16)
        expected_tax8 = company.round(base_by_rate[8.0] * 0.08)
        expected_tax = company.round(expected_tax16 + expected_tax8)
        expected_total = company.round(expected_untaxed + expected_tax)
        self.assertAlmostEqual(
            abs(invoice.amount_untaxed_signed), expected_untaxed, delta=0.02
        )
        self.assertAlmostEqual(abs(invoice.amount_tax_signed), expected_tax, delta=0.02)
        self.assertAlmostEqual(
            abs(invoice.amount_total_signed), expected_total, delta=0.02
        )

        tax_lines = invoice.line_ids.filtered("tax_line_id")
        self.assertEqual(len(tax_lines), 2)
        tax_by_percent = {
            line.tax_line_id.amount: abs(line.balance) for line in tax_lines
        }
        self.assertAlmostEqual(tax_by_percent[16.0], expected_tax16, places=2)
        self.assertAlmostEqual(tax_by_percent[8.0], expected_tax8, places=2)

        invoice.action_post()
        self.assertAlmostEqual(abs(invoice.amount_tax_signed), expected_tax, delta=0.02)
        self.assertAlmostEqual(
            abs(invoice.amount_total_signed), expected_total, delta=0.02
        )

    def test_multi_product_mixed_taxes_reject_unrounded_company_base(self):
        """Guard: mixed taxes follow rounded company units, not a flat rate."""
        currency = self._fractional_currency()
        tax16 = self._sale_percent_tax(16)
        tax8 = self._sale_percent_tax(8)
        specs = [
            {
                "name": "A",
                "price_unit": 1.43234234,
                "quantity": 1.0,
                "tax": tax16,
                "foreign": 1.43,
            },
            {
                "name": "B",
                "price_unit": 9.87654321,
                "quantity": 5.0,
                "tax": tax8,
                "foreign": 49.38,
            },
        ]
        invoice = self._create_fractional_multi_tax_invoice(currency, specs)
        self._assert_lines_fixed_company_base(invoice, specs)
        expected_untaxed = sum(
            self._company_base_from_foreign_unit(
                spec["price_unit"],
                quantity=spec.get("quantity", 1.0),
            )
            for spec in specs
        )
        expected_tax = self.env.company.currency_id.round(
            self._company_base_from_foreign_unit(1.43234234) * 0.16
            + self._company_base_from_foreign_unit(9.87654321, quantity=5.0) * 0.08
        )
        self.assertAlmostEqual(
            abs(invoice.amount_untaxed_signed), expected_untaxed, delta=0.02
        )
        self.assertAlmostEqual(abs(invoice.amount_tax_signed), expected_tax, delta=0.02)

    def _invoice_rate_change_tax(self, price_unit, quantity):
        self.env.company.tax_calculation_rounding_method = "round_globally"
        company_currency = self.env.company.currency_id
        if company_currency._account_currency_price_precision() is not None:
            company_currency.price_precision = 4
        else:
            precision = self.env["decimal.precision"].search(
                [("name", "=", "Product Price")], limit=1
            )
            if precision:
                precision.digits = 4
        tax = self._sale_percent_tax(16)
        self.setup_other_currency("EUR", rates=[("2026-10-01", 0.01)])
        invoice = self.env["account.move"].create(
            {
                "move_type": "out_invoice",
                "partner_id": self.partner_a.id,
                "invoice_date": "2026-10-23",
                "date": "2026-10-23",
                "currency_id": self.foreign_currency.id,
                "invoice_line_ids": [
                    (
                        0,
                        0,
                        {
                            "name": "Rate change",
                            "quantity": quantity,
                            "price_unit": price_unit,
                            "tax_ids": [(6, 0, tax.ids)],
                        },
                    )
                ],
            }
        )
        foreign_tax = invoice.amount_tax
        invoice.invoice_currency_rate = 0.0011259761227755357
        company = self.env.company.currency_id
        return invoice, foreign_tax, company

    def test_rate_change_fractional_unit_keeps_tax_percent_of_company_base(self):
        """Extra price decimals: company IVA stays 16% of the base after a rate write.

        ``round(usd_tax / rate)`` is a different amount. Posted invoices are
        left untouched; only a later rate write on a draft takes this path.
        """
        invoice, foreign_tax, company = self._invoice_rate_change_tax(6.28595, 8.0)
        base = abs(invoice.amount_untaxed_signed)
        tax_amount = abs(invoice.amount_tax_signed)
        expected = company.round(base * 0.16)
        converted = company.round(invoice.amount_tax / invoice.invoice_currency_rate)
        self.assertAlmostEqual(invoice.amount_tax, foreign_tax, places=2)
        self.assertAlmostEqual(tax_amount, expected, places=2)
        self.assertNotAlmostEqual(expected, converted, places=2)

    def test_rate_change_even_price_company_tax_matches_both_formulas(self):
        """Prices that divide evenly already match. A rate write must not move them."""
        invoice, foreign_tax, company = self._invoice_rate_change_tax(15.0, 4.0)
        base = abs(invoice.amount_untaxed_signed)
        tax_amount = abs(invoice.amount_tax_signed)
        expected = company.round(base * 0.16)
        converted = company.round(invoice.amount_tax / invoice.invoice_currency_rate)
        self.assertAlmostEqual(invoice.amount_tax, foreign_tax, places=2)
        self.assertAlmostEqual(tax_amount, expected, places=2)
        self.assertAlmostEqual(tax_amount, converted, places=2)

    def _included_percent_tax(self, amount, type_tax_use="sale"):
        tax = self._sale_percent_tax(
            amount,
            type_tax_use=type_tax_use,
            price_include_override="tax_included",
        )
        self.assertTrue(tax.price_include)
        return tax

    def _create_taxed_move(
        self,
        currency,
        tax,
        price_unit,
        quantity=1.0,
        discount=0.0,
        invoice_date="2024-01-10",
        move_type="out_invoice",
    ):
        return self.env["account.move"].create(
            {
                "move_type": move_type,
                "partner_id": self.partner_a.id,
                "invoice_date": invoice_date,
                "date": invoice_date,
                "currency_id": currency.id,
                "invoice_line_ids": [
                    (
                        0,
                        0,
                        {
                            "name": "Included tax line",
                            "quantity": quantity,
                            "price_unit": price_unit,
                            "discount": discount,
                            "tax_ids": [(6, 0, tax.ids)],
                        },
                    )
                ],
            }
        )

    def _assert_included_matches_native_company_invoice(
        self,
        foreign,
        price_unit,
        quantity=1.0,
        discount=0.0,
        invoice_date="2024-01-10",
        move_type="out_invoice",
    ):
        """Company amounts of a price-included tax follow a native company invoice.

        The foreign unit is converted with the same rounding as an excluded tax
        (``round(unit / rate, company currency price precision)``). That company
        unit, with the same included tax, is the expected base, tax and total.
        """
        line = foreign.invoice_line_ids
        company_pu = foreign._account_currency_company_price_unit_from_foreign_unit(
            price_unit
        )
        native = self._create_taxed_move(
            self.env.company.currency_id,
            line.tax_ids,
            company_pu,
            quantity=quantity,
            discount=discount,
            invoice_date=invoice_date,
            move_type=move_type,
        )
        native_line = native.invoice_line_ids
        company = self.env.company.currency_id
        pairs = {
            "subtotal_currency": (
                line.price_subtotal_currency,
                native_line.price_subtotal,
            ),
            "total_currency": (line.price_total_currency, native_line.price_total),
            "balance": (abs(line.balance), abs(native_line.balance)),
            "untaxed_signed": (
                abs(foreign.amount_untaxed_signed),
                abs(native.amount_untaxed_signed),
            ),
            "tax_signed": (
                abs(foreign.amount_tax_signed),
                abs(native.amount_tax_signed),
            ),
            "total_signed": (
                abs(foreign.amount_total_signed),
                abs(native.amount_total_signed),
            ),
        }
        mismatches = {
            key: (company.round(got), company.round(expected))
            for key, (got, expected) in pairs.items()
            if company.compare_amounts(got, expected)
        }
        self.assertFalse(
            mismatches,
            f"Included tax diverges from a company-currency invoice at unit "
            f"{company_pu}. Foreign price_subtotal={line.price_subtotal} "
            f"price_total={line.price_total} "
            f"unit_company={line.price_unit_company_currency}. "
            f"Native price_subtotal={native_line.price_subtotal} "
            f"price_total={native_line.price_total}. Mismatches={mismatches}",
        )
        self.assertAlmostEqual(line.price_unit_company_currency, company_pu)
        return native

    def test_included_tax_matches_native_company_invoice(self):
        """116 with 16% included at rate 2 is a company unit of 58, base 50."""
        tax = self._included_percent_tax(16)
        foreign = self._create_taxed_move(self.foreign_currency, tax, price_unit=116.0)
        line = foreign.invoice_line_ids
        self.assertAlmostEqual(foreign.invoice_currency_rate, 2.0)
        self.assertAlmostEqual(line.price_total, 116.0)
        self.assertAlmostEqual(line.price_subtotal, 100.0)
        self._assert_included_matches_native_company_invoice(foreign, 116.0)
        foreign.action_post()
        self._assert_included_matches_native_company_invoice(foreign, 116.0)

    def test_included_tax_rounding_keeps_paid_company_total(self):
        """7.00 with 16% included stays 7.00. base * 16% would book 6.99."""
        tax = self._included_percent_tax(16)
        foreign = self._create_taxed_move(self.foreign_currency, tax, price_unit=14.0)
        self._assert_included_matches_native_company_invoice(foreign, 14.0)
        line = foreign.invoice_line_ids
        self.assertAlmostEqual(line.price_subtotal_currency, 6.03, places=2)
        self.assertAlmostEqual(line.price_total_currency, 7.00, places=2)

    def test_included_tax_quantity_matches_native_company_invoice(self):
        tax = self._included_percent_tax(16)
        foreign = self._create_taxed_move(
            self.foreign_currency,
            tax,
            price_unit=116.0,
            quantity=3.0,
        )
        line = foreign.invoice_line_ids
        self.assertAlmostEqual(line.price_total, 348.0)
        self.assertAlmostEqual(line.price_subtotal, 300.0)
        self._assert_included_matches_native_company_invoice(
            foreign, 116.0, quantity=3.0
        )

    def test_included_tax_discount_matches_native_company_invoice(self):
        # Vendor bill: customer invoices may forbid per-line discount in this DB.
        tax = self._included_percent_tax(16, type_tax_use="purchase")
        foreign = self._create_taxed_move(
            self.foreign_currency,
            tax,
            price_unit=116.0,
            quantity=2.0,
            discount=10.0,
            move_type="in_invoice",
        )
        line = foreign.invoice_line_ids
        self.assertAlmostEqual(line.price_total, 208.8)
        self.assertAlmostEqual(line.price_subtotal, 180.0)
        self._assert_included_matches_native_company_invoice(
            foreign,
            116.0,
            quantity=2.0,
            discount=10.0,
            move_type="in_invoice",
        )

    def test_included_tax_fractional_unit_matches_native_company_invoice(self):
        """Included unit with many decimals still uses the rounded company unit."""
        self.env.company.tax_calculation_rounding_method = "round_globally"
        tax = self._included_percent_tax(16)
        currency = self.setup_other_currency(
            "EUR",
            rates=[("2026-10-01", FRACTIONAL_RATE)],
        )
        price_unit = 1.43234234 * 1.16
        foreign = self._create_taxed_move(
            currency,
            tax,
            price_unit=price_unit,
            invoice_date="2026-10-23",
        )
        line = foreign.invoice_line_ids
        self.assertGreater(line.price_total, line.price_subtotal)
        self.assertTrue(line.tax_ids.price_include)
        self._assert_included_matches_native_company_invoice(
            foreign,
            price_unit,
            invoice_date="2026-10-23",
        )
        foreign.action_post()
        self._assert_included_matches_native_company_invoice(
            foreign,
            price_unit,
            invoice_date="2026-10-23",
        )

    def test_included_tax_manual_company_total_extracts_base(self):
        """Typing the company total of an included tax stores the company base."""
        tax = self._included_percent_tax(16)
        foreign = self._create_taxed_move(self.foreign_currency, tax, price_unit=116.0)
        with Form(foreign) as move_form:
            with move_form.invoice_line_ids.edit(0) as line_form:
                line_form.price_total_currency = 46.4
                self.assertTrue(line_form.manually_price_subtotal_currency)
                self.assertAlmostEqual(line_form.price_subtotal_currency, 40.0)
        line = foreign.invoice_line_ids
        self.assertAlmostEqual(line.price_total, 116.0)
        self.assertAlmostEqual(line.price_subtotal, 100.0)
        self.assertAlmostEqual(line.price_total_currency, 46.4)
        self.assertAlmostEqual(line.price_subtotal_currency, 40.0)
        self.assertAlmostEqual(line.currency_rate, 2.5)
        self.assertAlmostEqual(abs(line.balance), 40.0)

    def _create_company_invoice(self, price_unit=100.0, quantity=1.0, tax=None):
        return self.env["account.move"].create(
            {
                "move_type": "out_invoice",
                "partner_id": self.partner_a.id,
                "invoice_date": "2024-01-10",
                "currency_id": self.env.company.currency_id.id,
                "invoice_line_ids": [
                    (
                        0,
                        0,
                        {
                            "name": "Company currency line",
                            "quantity": quantity,
                            "price_unit": price_unit,
                            "tax_ids": [(6, 0, tax.ids if tax else [])],
                        },
                    )
                ],
            }
        )

    def _create_zero_invoice(self, quantity=1.0, price_unit=0.0):
        return self.env["account.move"].create(
            {
                "move_type": "out_invoice",
                "partner_id": self.partner_a.id,
                "invoice_date": "2024-01-10",
                "currency_id": self.foreign_currency.id,
                "invoice_line_ids": [
                    (
                        0,
                        0,
                        {
                            "name": "Zero line",
                            "quantity": quantity,
                            "price_unit": price_unit,
                            "tax_ids": [(6, 0, [])],
                        },
                    )
                ],
            }
        )

    def _create_refunded_taxed_invoice(self):
        tax = self._sale_percent_tax(16)
        invoice = self.env["account.move"].create(
            {
                "move_type": "out_invoice",
                "partner_id": self.partner_a.id,
                "invoice_date": "2024-01-10",
                "currency_id": self.foreign_currency.id,
                "invoice_line_ids": [
                    (
                        0,
                        0,
                        {
                            "name": "Refund basis",
                            "quantity": 3.0,
                            "price_unit": 40.0,
                            "discount": 8.0,
                            "tax_ids": [(6, 0, tax.ids)],
                        },
                    )
                ],
            }
        )
        invoice.action_post()
        refund = invoice._reverse_moves(
            default_values_list=[{"invoice_date": fields.Date.to_date("2024-01-10")}]
        )
        return invoice, refund

    def test_company_currency_invoice_amounts(self):
        invoice = self._create_company_invoice(price_unit=50.0, quantity=2.0)
        line = invoice.invoice_line_ids
        self.assertAlmostEqual(line.price_subtotal_currency, 100.0)
        self.assertAlmostEqual(line.price_total_currency, 100.0)
        self.assertAlmostEqual(line.price_unit_company_currency, 50.0)
        line.write({"price_unit_company_currency": 60.0})
        self.assertFalse(line.manually_price_unit_company_currency)
        line.price_unit_company_currency = 50.0
        line._onchange_price_unit_company_currency()
        line._onchange_price_subtotal_currency()
        invoice._account_currency_apply_rounded_foreign_price_unit(line, {})
        self.assertAlmostEqual(
            invoice._account_currency_company_price_unit_from_foreign_unit(50.0),
            50.0,
        )
        self.assertFalse(invoice._account_currency_reapply_rate_from_prices())
        self.assertAlmostEqual(
            line._account_currency_company_currency_total_at_invoice_rate(), 100.0
        )
        self.assertAlmostEqual(line._account_currency_company_currency_total(), 100.0)

    def test_receipts_company_amounts(self):
        for move_type in ("out_receipt", "in_receipt"):
            receipt = self.env["account.move"].create(
                {
                    "move_type": move_type,
                    "partner_id": self.partner_a.id,
                    "invoice_date": "2024-01-10",
                    "currency_id": self.foreign_currency.id,
                    "invoice_line_ids": [
                        (
                            0,
                            0,
                            {
                                "name": f"{move_type} line",
                                "quantity": 1.0,
                                "price_unit": 100.0,
                                "tax_ids": [(6, 0, [])],
                            },
                        )
                    ],
                }
            )
            line = receipt.invoice_line_ids
            self.assertAlmostEqual(line.price_subtotal_currency, 50.0)
            self.assertAlmostEqual(line.price_total_currency, 50.0)
            self.assertAlmostEqual(line.price_unit_company_currency, 50.0)
            self.assertTrue(receipt.tax_totals["display_in_company_currency"])
            self.assertAlmostEqual(receipt.tax_totals["total_amount"], 50.0)

    def test_manual_company_total_inverse(self):
        invoice = self._create_invoice()
        line = invoice.invoice_line_ids
        line.write({"price_total_currency": 60.0})
        self.assertTrue(line.manually_price_subtotal_currency)
        self.assertAlmostEqual(line.price_subtotal_currency, 60.0)
        self.assertAlmostEqual(line.currency_rate, 100.0 / 60.0, places=6)
        line.write({"price_total_currency": 50.0})
        self.assertFalse(line.manually_price_subtotal_currency)
        self.assertAlmostEqual(line.price_subtotal_currency, 50.0)

        zero_total = self._create_invoice()
        zero_total.invoice_line_ids.write({"price_total_currency": 0.0})
        self.assertFalse(zero_total.invoice_line_ids.manually_price_subtotal_currency)

        zero_subtotal = self._create_invoice()
        zero_subtotal.invoice_line_ids.write({"price_subtotal_currency": 0.0})
        self.assertFalse(
            zero_subtotal.invoice_line_ids.manually_price_subtotal_currency
        )

        reset = self._create_invoice()
        reset.invoice_line_ids.with_context(
            account_currency_resetting_company_amounts=True
        ).write(
            {
                "price_subtotal_currency": 10.0,
                "price_total_currency": 12.0,
            }
        )

    def test_company_unit_price_inverse_edges(self):
        bill = self._create_invoice(move_type="in_invoice")
        line = bill.invoice_line_ids
        line.write({"price_unit_company_currency": 50.0})
        self.assertFalse(line.manually_price_unit_company_currency)
        line.price_unit_company_currency = 50.0
        line._onchange_price_unit_company_currency()
        self.assertFalse(line.manually_price_unit_company_currency)
        line.write({"price_unit_company_currency": 60.0})
        self.assertTrue(line.manually_price_unit_company_currency)
        line.price_unit_company_currency = 0.0
        line._onchange_price_unit_company_currency()
        self.assertTrue(line.manually_price_unit_company_currency)
        self.assertAlmostEqual(line.price_subtotal_currency, 0.0)
        line.write({"price_unit_company_currency": 0.0})
        self.assertAlmostEqual(line.price_subtotal_currency, 0.0)

        zero_bill = self._create_invoice(move_type="in_invoice")
        zero_line = zero_bill.invoice_line_ids
        zero_line.write({"price_unit": 0.0})
        zero_line.write({"price_unit_company_currency": 0.0})
        self.assertFalse(zero_line.manually_price_unit_company_currency)

    def test_apply_rounded_foreign_price_unit_guards(self):
        invoice = self._create_invoice()
        line = invoice.invoice_line_ids
        invoice.with_context(
            account_currency_unrounded_tax_base=True
        )._account_currency_apply_rounded_foreign_price_unit(line, {})
        entry = self.env["account.move"].new({"move_type": "entry"})
        entry._account_currency_apply_rounded_foreign_price_unit(line, {})
        company_invoice = self._create_company_invoice()
        company_invoice._account_currency_apply_rounded_foreign_price_unit(
            company_invoice.invoice_line_ids, {}
        )
        section = self.env["account.move.line"].new({"display_type": "line_section"})
        invoice._account_currency_apply_rounded_foreign_price_unit(section, {})

    def test_fixed_tax_company_total_from_foreign_total(self):
        country = self.env.company.account_fiscal_country_id
        tax_group = self.env["account.tax.group"].create(
            {
                "name": "Fixed Tax Group",
                "company_id": self.env.company.id,
                "country_id": country.id,
            }
        )
        tax = self.env["account.tax"].create(
            {
                "name": "Fixed 5",
                "amount_type": "fixed",
                "amount": 5.0,
                "type_tax_use": "sale",
                "tax_group_id": tax_group.id,
                "country_id": country.id,
            }
        )
        invoice = self.env["account.move"].create(
            {
                "move_type": "out_invoice",
                "partner_id": self.partner_a.id,
                "invoice_date": "2024-01-10",
                "currency_id": self.foreign_currency.id,
                "invoice_line_ids": [
                    (
                        0,
                        0,
                        {
                            "name": "Fixed tax line",
                            "quantity": 1.0,
                            "price_unit": 100.0,
                            "tax_ids": [(6, 0, tax.ids)],
                        },
                    )
                ],
            }
        )
        line = invoice.invoice_line_ids
        self.assertAlmostEqual(line.price_subtotal_currency, 50.0)
        self.assertAlmostEqual(line.price_total_currency, 52.5, places=2)
        self.assertAlmostEqual(invoice.tax_totals["tax_amount"], 2.5, places=2)
        self.assertAlmostEqual(invoice.tax_totals["total_amount"], 52.5, places=2)
        invoice.action_post()
        tax_line = invoice.line_ids.filtered("tax_line_id")
        self.assertAlmostEqual(abs(tax_line.balance), 2.5, places=2)
        self.assertAlmostEqual(abs(invoice.amount_total_signed), 52.5, places=2)
        self.assertAlmostEqual(invoice.tax_totals["tax_amount"], 2.5, places=2)
        self.assertAlmostEqual(invoice.tax_totals["total_amount"], 52.5, places=2)

    def test_fixed_included_tax_company_amounts(self):
        country = self.env.company.account_fiscal_country_id
        tax_group = self.env["account.tax.group"].create(
            {
                "name": "Fixed Included Group",
                "company_id": self.env.company.id,
                "country_id": country.id,
            }
        )
        tax = self.env["account.tax"].create(
            {
                "name": "Fixed 5 Included",
                "amount_type": "fixed",
                "amount": 5.0,
                "type_tax_use": "sale",
                "price_include_override": "tax_included",
                "tax_group_id": tax_group.id,
                "country_id": country.id,
            }
        )
        invoice = self.env["account.move"].create(
            {
                "move_type": "out_invoice",
                "partner_id": self.partner_a.id,
                "invoice_date": "2024-01-10",
                "currency_id": self.foreign_currency.id,
                "invoice_line_ids": [
                    (
                        0,
                        0,
                        {
                            "name": "Fixed included line",
                            "quantity": 1.0,
                            "price_unit": 100.0,
                            "tax_ids": [(6, 0, tax.ids)],
                        },
                    )
                ],
            }
        )
        line = invoice.invoice_line_ids
        self.assertAlmostEqual(line.price_subtotal, 95.0)
        self.assertAlmostEqual(line.price_total, 100.0)
        self.assertAlmostEqual(line.price_subtotal_currency, 47.5)
        self.assertAlmostEqual(line.price_total_currency, 50.0)
        self.assertAlmostEqual(invoice.tax_totals["base_amount"], 47.5, places=2)
        self.assertAlmostEqual(invoice.tax_totals["tax_amount"], 2.5, places=2)
        self.assertAlmostEqual(invoice.tax_totals["total_amount"], 50.0, places=2)
        invoice.action_post()
        tax_line = invoice.line_ids.filtered("tax_line_id")
        self.assertAlmostEqual(abs(tax_line.balance), 2.5, places=2)
        self.assertAlmostEqual(abs(invoice.amount_total_signed), 50.0, places=2)
        self.assertAlmostEqual(line.price_subtotal_currency, 47.5)
        self.assertAlmostEqual(line.price_total_currency, 50.0)

    def test_fixed_included_with_percent_included(self):
        country = self.env.company.account_fiscal_country_id
        tax_group = self.env["account.tax.group"].create(
            {
                "name": "Fixed Included Mix Group",
                "company_id": self.env.company.id,
                "country_id": country.id,
            }
        )
        fixed = self.env["account.tax"].create(
            {
                "name": "Fixed 5 Included Mix",
                "amount_type": "fixed",
                "amount": 5.0,
                "type_tax_use": "sale",
                "price_include_override": "tax_included",
                "tax_group_id": tax_group.id,
                "country_id": country.id,
            }
        )
        percent = self._included_percent_tax(16)
        invoice = self._create_taxed_move(
            self.foreign_currency, fixed + percent, price_unit=100.0
        )
        line = invoice.invoice_line_ids
        self.assertAlmostEqual(line.price_subtotal, 81.90, places=2)
        self.assertAlmostEqual(line.price_total, 100.0)
        self.assertAlmostEqual(line.price_subtotal_currency, 40.95, places=2)
        self.assertAlmostEqual(line.price_total_currency, 50.0)
        self.assertAlmostEqual(invoice.tax_totals["base_amount"], 40.95, places=2)
        self.assertAlmostEqual(invoice.tax_totals["tax_amount"], 9.05, places=2)
        self.assertAlmostEqual(invoice.tax_totals["total_amount"], 50.0, places=2)
        invoice.action_post()
        tax_lines = invoice.line_ids.filtered("tax_line_id")
        self.assertAlmostEqual(
            sum(abs(tax_line.balance) for tax_line in tax_lines), 9.05, places=2
        )
        self.assertAlmostEqual(abs(invoice.amount_total_signed), 50.0, places=2)

    def test_fixed_include_base_amount(self):
        country = self.env.company.account_fiscal_country_id
        tax_group = self.env["account.tax.group"].create(
            {
                "name": "Fixed Include Base Group",
                "company_id": self.env.company.id,
                "country_id": country.id,
            }
        )
        fixed = self.env["account.tax"].create(
            {
                "name": "Fixed 5 Include Base",
                "amount_type": "fixed",
                "amount": 5.0,
                "type_tax_use": "sale",
                "include_base_amount": True,
                "tax_group_id": tax_group.id,
                "country_id": country.id,
            }
        )
        percent = self._sale_percent_tax(16)
        percent.sequence = 2
        invoice = self._create_taxed_move(
            self.foreign_currency, fixed + percent, price_unit=100.0
        )
        line = invoice.invoice_line_ids
        self.assertAlmostEqual(line.price_subtotal, 100.0)
        self.assertAlmostEqual(line.price_total, 121.80, places=2)
        self.assertAlmostEqual(line.price_subtotal_currency, 50.0)
        self.assertAlmostEqual(line.price_total_currency, 60.90, places=2)
        self.assertAlmostEqual(invoice.tax_totals["base_amount"], 50.0, places=2)
        self.assertAlmostEqual(invoice.tax_totals["tax_amount"], 10.90, places=2)
        self.assertAlmostEqual(invoice.tax_totals["total_amount"], 60.90, places=2)
        invoice.action_post()
        tax_lines = invoice.line_ids.filtered("tax_line_id")
        self.assertAlmostEqual(
            sum(abs(tax_line.balance) for tax_line in tax_lines), 10.90, places=2
        )
        self.assertAlmostEqual(abs(invoice.amount_total_signed), 60.90, places=2)

    def test_included_tax_zero_base_total(self):
        tax = self._included_percent_tax(16)
        invoice = self._create_taxed_move(
            self.foreign_currency, tax, price_unit=116.0, quantity=0.0
        )
        line = invoice.invoice_line_ids
        self.assertAlmostEqual(line.price_subtotal_currency, 0.0)
        self.assertAlmostEqual(
            line._account_currency_company_total_for_included_taxes(10.0), 10.0
        )

    def test_included_tax_round_per_line(self):
        self.env.company.tax_calculation_rounding_method = "round_per_line"
        tax = self._included_percent_tax(16)
        foreign = self._create_taxed_move(self.foreign_currency, tax, price_unit=116.0)
        line = foreign.invoice_line_ids
        self.assertAlmostEqual(line.price_subtotal_currency, 50.0)
        self.assertAlmostEqual(line.price_total_currency, 58.0)

    def test_convert_fixed_taxes_helper(self):
        fixed = self.env["account.tax"].create(
            {
                "name": "Helper Fixed 5",
                "amount_type": "fixed",
                "amount": 5.0,
                "type_tax_use": "sale",
            }
        )
        percent = self._sale_percent_tax(16)
        computation = {
            "taxes_data": [
                {
                    "tax": percent,
                    "tax_amount": 8.0,
                    "base_amount": 50.0,
                    "price_include": False,
                },
                {
                    "tax": fixed,
                    "tax_amount": 5.0,
                    "base_amount": 50.0,
                    "price_include": False,
                },
            ],
            "total_excluded": 50.0,
            "total_included": 63.0,
        }
        res = fixed._account_currency_convert_fixed_taxes(computation, 2.0)
        self.assertAlmostEqual(res["taxes_data"][0]["tax_amount"], 8.0)
        self.assertAlmostEqual(res["taxes_data"][1]["tax_amount"], 2.5)
        self.assertAlmostEqual(res["total_included"], 60.5)

        included = {
            "taxes_data": [
                {
                    "tax": fixed,
                    "tax_amount": 5.0,
                    "base_amount": 45.0,
                    "price_include": True,
                },
            ],
            "total_excluded": 45.0,
            "total_included": 50.0,
        }
        res = fixed._account_currency_convert_fixed_taxes(included, 2.0)
        self.assertAlmostEqual(res["taxes_data"][0]["tax_amount"], 2.5)
        self.assertAlmostEqual(res["taxes_data"][0]["base_amount"], 47.5)
        self.assertAlmostEqual(res["total_excluded"], 47.5)
        self.assertAlmostEqual(res["total_included"], 50.0)

        empty = {"taxes_data": []}
        self.assertIs(fixed._account_currency_convert_fixed_taxes(empty, 0.0), empty)

    def test_manual_tax_amounts_base_line(self):
        tax = self._sale_percent_tax(16)
        invoice = self._create_invoice()
        line = invoice.invoice_line_ids
        line.write({"tax_ids": [(6, 0, tax.ids)]})
        base_line = tax._prepare_base_line_for_taxes_computation(
            line,
            tax_ids=tax,
            price_unit=100.0,
            quantity=1.0,
            currency_id=self.foreign_currency,
            rate=2.0,
            account_currency_company_price_unit=50.0,
            manual_total_excluded=60.0,
            manual_total_excluded_currency=120.0,
            manual_tax_amounts={
                str(tax.id): {
                    "base_amount": 60.0,
                    "tax_amount": 10.0,
                    "base_amount_currency": 120.0,
                    "tax_amount_currency": 20.0,
                }
            },
        )
        tax._add_tax_details_in_base_line(base_line, self.env.company)
        tax._round_base_lines_tax_details([base_line], self.env.company)
        details = base_line["tax_details"]
        self.assertAlmostEqual(details["total_excluded"], 60.0)
        self.assertAlmostEqual(details["total_excluded_currency"], 120.0)
        self.assertAlmostEqual(details["total_included"], 70.0)
        self.assertAlmostEqual(details["total_included_currency"], 140.0)
        tax_data = details["taxes_data"][0]
        self.assertAlmostEqual(tax_data["base_amount"], 60.0)
        self.assertAlmostEqual(tax_data["tax_amount"], 10.0)

    def test_cash_rounding_company_totals(self):
        tax = self._sale_percent_tax(16)
        invoice = self.env["account.move"].create(
            {
                "move_type": "out_invoice",
                "partner_id": self.partner_a.id,
                "invoice_date": "2024-01-10",
                "currency_id": self.foreign_currency.id,
                "invoice_cash_rounding_id": self.cash_rounding_a.id,
                "invoice_line_ids": [
                    (
                        0,
                        0,
                        {
                            "name": "Cash rounding",
                            "quantity": 1.0,
                            "price_unit": 100.03,
                            "tax_ids": [(6, 0, tax.ids)],
                        },
                    )
                ],
            }
        )
        line = invoice.invoice_line_ids
        self.assertAlmostEqual(line.price_subtotal_currency, 50.02, places=2)
        self.assertAlmostEqual(line.price_total_currency, 58.02, places=2)
        self.assertAlmostEqual(invoice.tax_totals["total_amount"], 58.03, places=2)
        self.assertAlmostEqual(invoice.amount_total_signed, 58.03, places=2)
        invoice.action_post()
        self.assertAlmostEqual(sum(invoice.line_ids.mapped("balance")), 0.0, places=2)
        self.assertAlmostEqual(invoice.tax_totals["total_amount"], 58.03, places=2)

    def test_copy_invoice_recomputes_automatic_company_amounts(self):
        invoice = self._create_invoice()
        copy = invoice.copy(default={"invoice_date": "2024-02-10"})
        line = copy.invoice_line_ids
        self.assertAlmostEqual(copy.invoice_currency_rate, 4.0)
        self.assertAlmostEqual(line.price_subtotal_currency, 25.0)
        self.assertAlmostEqual(line.price_total_currency, 25.0)
        self.assertAlmostEqual(line.price_unit_company_currency, 25.0)
        self.assertFalse(line.manually_price_subtotal_currency)
        self.assertFalse(line.warning_rate_difference)

    def test_copy_invoice_keeps_manual_company_amounts(self):
        invoice = self._create_invoice()
        line = invoice.invoice_line_ids
        line.write(
            {
                "price_subtotal_currency": 40.0,
                "manually_price_subtotal_currency": True,
            }
        )
        copy = invoice.copy(default={"invoice_date": "2024-02-10"})
        copied_line = copy.invoice_line_ids
        self.assertAlmostEqual(copied_line.price_subtotal_currency, 40.0)
        self.assertAlmostEqual(copied_line.price_total_currency, 40.0)
        self.assertTrue(copied_line.manually_price_subtotal_currency)
        self.assertTrue(copied_line.warning_rate_difference)

    def test_copy_refund_recomputes_automatic_company_amounts(self):
        _invoice, refund = self._create_refunded_taxed_invoice()
        refund_copy = refund.copy(default={"invoice_date": "2024-02-10"})
        line = refund_copy.invoice_line_ids.filtered(
            lambda line: line.display_type == "product"
        )
        self.assertFalse(refund_copy.reversed_entry_id)
        self.assertAlmostEqual(refund_copy.invoice_currency_rate, 4.0)
        self.assertAlmostEqual(line.price_subtotal_currency, 27.6, places=2)
        self.assertFalse(line.manually_price_subtotal_currency)

    def test_company_amount_onchange_guards(self):
        tax = self._sale_percent_tax(16)
        invoice = self._create_taxed_move(self.foreign_currency, tax, price_unit=116.0)
        tax_line = invoice.line_ids.filtered("tax_line_id")
        tax_line._onchange_price_subtotal_currency()
        tax_line._onchange_price_total_currency()

        zero_invoice = self._create_company_invoice(price_unit=0.0)
        with Form(zero_invoice) as move_form:
            with move_form.invoice_line_ids.edit(0) as line_form:
                line_form.price_total_currency = 5.0

        entry = self.env["account.move"].new({"move_type": "entry"})
        entry_line = self.env["account.move.line"].new({"move_id": entry.id})
        self.assertFalse(entry_line._account_currency_has_rate_difference())
        self.assertFalse(
            self.env["account.move.line"]
            .new({})
            ._account_currency_stale_company_total()
        )
        self.assertEqual(
            entry_line._account_currency_company_currency_total_at_invoice_rate(),
            0.0,
        )

        section = self.env["account.move.line"].new({"display_type": "line_section"})
        section._inverse_price_subtotal_currency()
        section._inverse_price_total_currency()

        zero_foreign = self._create_invoice()
        zero_foreign.invoice_line_ids.write({"price_unit": 0.0})
        zero_foreign.invoice_line_ids._inverse_price_unit_company_currency()
        self.assertFalse(
            zero_foreign.invoice_line_ids.manually_price_unit_company_currency
        )

    def test_view_labels_include_company_currency_symbol(self):
        symbol = self.env.company.currency_id.symbol
        if not symbol:
            self.skipTest("company currency has no symbol")
        view = self.env.ref("account.view_move_form")
        result = self.env["account.move"].get_views([(view.id, "form")])
        fields = result["models"]["account.move.line"]["fields"]
        field_names = [
            "price_unit_company_currency",
            "price_subtotal_currency",
            "price_total_currency",
        ]
        base = self.env["account.move.line"].fields_get(field_names)
        for field_name in field_names:
            self.assertEqual(
                fields[field_name]["string"],
                f"{base[field_name]['string']} ({symbol})",
            )

        line_views = self.env["account.move.line"].get_views(
            [(self.env.ref("account.view_move_line_tree").id, "list")]
        )
        self.assertIn("models", line_views)

        fake_env = SimpleNamespace(
            company=SimpleNamespace(
                currency_id=SimpleNamespace(symbol="XYZ"),
            )
        )
        no_fields = {"models": {"account.move.line": {"fields": {}}}}
        self.assertIs(apply_company_currency_labels(fake_env, no_fields), no_fields)

        no_symbol_env = SimpleNamespace(
            company=SimpleNamespace(
                currency_id=SimpleNamespace(symbol=""),
            )
        )
        no_symbol = {
            "models": {
                "account.move.line": {
                    "fields": {
                        "price_unit_company_currency": {"string": "Price"},
                    }
                }
            }
        }
        self.assertIs(
            apply_company_currency_labels(no_symbol_env, no_symbol),
            no_symbol,
        )
        self.assertEqual(
            no_symbol["models"]["account.move.line"]["fields"][
                "price_unit_company_currency"
            ]["string"],
            "Price",
        )

        labels = {
            "price_unit_company_currency": {},
            "price_subtotal_currency": {"string": "Subtotal (XYZ)"},
            "price_total_currency": {"string": "Total"},
        }
        result = {"models": {"account.move.line": {"fields": labels}}}
        apply_company_currency_labels(fake_env, result)
        self.assertNotIn("string", labels["price_unit_company_currency"])
        self.assertEqual(
            labels["price_subtotal_currency"]["string"],
            "Subtotal (XYZ)",
        )
        self.assertEqual(labels["price_total_currency"]["string"], "Total (XYZ)")
