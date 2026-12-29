# Copyright 2026 La Casa del Carpintero
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl.html).

from odoo import Command, fields
from odoo.exceptions import AccessError
from odoo.tests import tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon

ASK = {"currency_rate_confirmation_ask": True}


@tagged("post_install", "-at_install")
class TestCurrencyRateDailyConfirm(AccountTestInvoicingCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.today = fields.Date.context_today(cls.env.user)
        # 2 units of the other currency per unit of the company currency:
        # the rate of the day is 0.5 company units per unit.
        cls.other = cls.setup_other_currency("EUR")
        cls.company = cls.company_data["company"]
        cls.company.currency_rate_daily_notice = True
        cls.Confirmation = cls.env["res.currency.rate.confirmation"]
        cls.Rate = cls.env["res.currency.rate"]
        cls.group_set = cls.env.ref("currency_rate_daily_confirm.group_set_rate")
        cls.group_change = cls.env.ref("currency_rate_daily_confirm.group_change_rate")
        cls.provider = cls.env["res.currency.rate.provider"].create(
            {
                "service": "ECB",
                "company_id": cls.company.id,
                "currency_ids": [Command.link(cls.other.id)],
            }
        )
        cls.user_invoicing = cls._create_new_internal_user(
            login="invoicing",
            groups="account.group_account_invoice",
            company_ids=[Command.set(cls.company.ids)],
            company_id=cls.company.id,
        )
        cls.user_setter = cls._create_new_internal_user(
            login="setter",
            groups="account.group_account_invoice,"
            "currency_rate_daily_confirm.group_set_rate",
            company_ids=[Command.set(cls.company.ids)],
            company_id=cls.company.id,
        )

    def _invoice(self, user=None, **vals):
        invoice = self.init_invoice(
            "out_invoice",
            invoice_date=self.today,
            amounts=[100.0],
            currency=self.other,
            **vals,
        )
        return invoice.with_user(user) if user else invoice

    def _wizard(self, action, user=None):
        """The window the action opens, as ``user`` uses it."""
        self.assertEqual(action["res_model"], "res.currency.rate.confirm.wizard")
        Wizard = self.env["res.currency.rate.confirm.wizard"]
        if user:
            Wizard = Wizard.with_user(user)
        return Wizard.browse(action["res_id"])

    def _confirmation(self, date=None):
        return self.Confirmation._get_for(
            self.company, self.other, date or self.today, create=False
        )

    def _rate_record(self, date=None):
        """The rate Odoo uses on ``date``: the one dated the day before."""
        return self.Rate.search(
            [
                ("company_id", "=", self.company.id),
                ("currency_id", "=", self.other.id),
                ("name", "=", fields.Date.subtract(date or self.today, days=1)),
            ]
        )

    def _publish(self, rate, date=None):
        """As a provider, ``rate`` company units per unit for ``date``."""
        return self.Rate.create(
            {
                "company_id": self.company.id,
                "currency_id": self.other.id,
                "name": fields.Date.subtract(date or self.today, days=1),
                "rate": 1 / rate,
                "provider_id": self.provider.id,
            }
        )

    def test_posting_from_the_screen_asks_for_the_rate(self):
        invoice = self._invoice()
        action = invoice.with_context(**ASK).action_post()
        wizard = self._wizard(action)
        self.assertEqual(invoice.state, "draft")
        self.assertAlmostEqual(wizard.suggested_rate, 0.5)
        self.assertEqual(wizard.move_ids, invoice)

    def test_accept_the_suggested_rate_posts(self):
        invoice = self._invoice(user=self.user_invoicing)
        wizard = self._wizard(
            invoice.with_context(**ASK).action_post(), user=self.user_invoicing
        )
        wizard.action_accept_suggested()
        self.assertEqual(invoice.state, "posted")
        confirmation = self._confirmation()
        self.assertEqual(confirmation.state, "confirmed")
        self.assertEqual(confirmation.source, "existing")
        self.assertEqual(confirmation.origin, "document")
        self.assertEqual(confirmation.confirmed_by_id, self.user_invoicing)
        # The next invoice of the day does not ask again.
        other_invoice = self._invoice()
        self.assertFalse(other_invoice.with_context(**ASK).action_post())
        self.assertEqual(other_invoice.state, "posted")

    def test_the_published_rate_is_suggested(self):
        self._publish(0.55)
        invoice = self._invoice()
        wizard = self._wizard(invoice.with_context(**ASK).action_post())
        self.assertAlmostEqual(wizard.suggested_rate, 0.55)
        wizard.action_accept_suggested()
        confirmation = self._confirmation()
        self.assertEqual(confirmation.source, "provider")
        self.assertAlmostEqual(confirmation.provider_rate, 0.55)
        self.assertAlmostEqual(invoice.invoice_currency_rate, 1 / 0.55)

    def test_own_rate_needs_the_permission(self):
        invoice = self._invoice(user=self.user_invoicing)
        wizard = self._wizard(
            invoice.with_context(**ASK).action_post(), user=self.user_invoicing
        )
        self.assertFalse(wizard.can_set_own)
        wizard.rate = 0.4
        with self.assertRaises(AccessError):
            wizard.action_use_own()
        self.assertEqual(invoice.state, "draft")

    def test_own_rate_is_used_by_the_draft(self):
        invoice = self._invoice(user=self.user_setter)
        self.assertAlmostEqual(invoice.invoice_currency_rate, 2.0)
        wizard = self._wizard(
            invoice.with_context(**ASK).action_post(), user=self.user_setter
        )
        self.assertTrue(wizard.can_set_own)
        wizard.rate = 0.4
        wizard.action_use_own()
        self.assertEqual(invoice.state, "posted")
        self.assertAlmostEqual(invoice.invoice_currency_rate, 2.5)
        self.assertAlmostEqual(
            invoice.amount_total_signed, invoice.amount_total * 0.4, places=2
        )
        confirmation = self._confirmation()
        self.assertEqual(confirmation.source, "own")
        self.assertAlmostEqual(confirmation.rate, 0.4)
        rate = self._rate_record()
        self.assertAlmostEqual(rate.inverse_company_rate, 0.4)
        self.assertFalse(rate.provider_id)

    def test_a_rate_typed_on_the_document_stays(self):
        invoice = self._invoice(user=self.user_setter)
        invoice.invoice_currency_rate = 3.0
        wizard = self._wizard(
            invoice.with_context(**ASK).action_post(), user=self.user_setter
        )
        wizard.rate = 0.4
        wizard.action_use_own()
        self.assertAlmostEqual(invoice.invoice_currency_rate, 3.0)

    def test_posting_by_code_takes_the_rate_odoo_has(self):
        invoice = self._invoice()
        invoice.action_post()
        self.assertEqual(invoice.state, "posted")
        confirmation = self._confirmation()
        self.assertEqual(confirmation.state, "confirmed")
        self.assertEqual(confirmation.origin, "auto")
        self.assertAlmostEqual(confirmation.rate, 0.5)

    def test_documents_in_the_company_currency_do_not_ask(self):
        invoice = self.init_invoice("out_invoice", amounts=[100.0], post=False)
        self.assertFalse(invoice.with_context(**ASK).action_post())
        self.assertEqual(invoice.state, "posted")
        self.assertFalse(self.Confirmation.search([]))

    def test_vendor_bills_do_not_ask(self):
        bill = self.init_invoice(
            "in_invoice",
            invoice_date=self.today,
            amounts=[100.0],
            currency=self.other,
        )
        self.assertFalse(bill.with_context(**ASK).action_post())
        self.assertEqual(bill.state, "posted")

    def test_the_provider_does_not_replace_a_decided_rate(self):
        confirmation = self.Confirmation._get_for(self.company, self.other, self.today)
        confirmation.with_user(self.user_setter)._confirm_rate(0.4)
        record = self._rate_record()
        record.write({"rate": 1 / 0.55, "provider_id": self.provider.id})
        self.assertAlmostEqual(record.inverse_company_rate, 0.4)
        self.assertFalse(record.provider_id)
        self.assertIn("0.55", " ".join(confirmation.message_ids.mapped("body")))

    def test_a_publication_asks_every_morning(self):
        self._publish(0.55)
        confirmation = self._confirmation()
        self.assertEqual(confirmation.state, "pending")
        self.assertAlmostEqual(confirmation.provider_rate, 0.55)
        self.assertIn(self.user_setter, confirmation.activity_ids.user_id)
        self.assertNotIn(self.user_invoicing, confirmation.activity_ids.user_id)
        # Deciding closes the activities.
        confirmation.with_user(self.user_setter)._confirm_rate(origin="notice")
        self.assertFalse(confirmation.activity_ids)

    def test_the_morning_notice_can_be_turned_off(self):
        self.company.currency_rate_daily_notice = False
        self._publish(0.55)
        self.assertFalse(self._confirmation())

    def test_a_decided_day_is_changed_only_with_the_permission(self):
        confirmation = self.Confirmation._get_for(self.company, self.other, self.today)
        confirmation.with_user(self.user_setter)._confirm_rate(0.4)
        with self.assertRaises(AccessError):
            confirmation.with_user(self.user_setter)._confirm_rate(0.45)
        self.user_setter.group_ids |= self.group_change
        confirmation.with_user(self.user_setter)._confirm_rate(0.45)
        self.assertAlmostEqual(confirmation.rate, 0.45)

    def test_customer_payment_from_the_screen_asks(self):
        payment = self.env["account.payment"].create(
            {
                "payment_type": "inbound",
                "partner_type": "customer",
                "partner_id": self.partner_a.id,
                "amount": 100.0,
                "currency_id": self.other.id,
                "date": self.today,
            }
        )
        wizard = self._wizard(payment.with_context(**ASK).action_post())
        self.assertEqual(payment.state, "draft")
        wizard.action_accept_suggested()
        self.assertNotEqual(payment.state, "draft")

    def test_register_payment_from_the_screen_asks(self):
        invoice = self._invoice()
        invoice.action_post()
        # Deciding the invoice's day does not decide another date.
        tomorrow = fields.Date.add(self.today, days=1)
        Register = self.env["account.payment.register"].with_context(
            active_model="account.move", active_ids=invoice.ids
        )
        vals = {"payment_date": tomorrow}
        # A localization may require more, as the SAT payment form in Mexico.
        payment_form = Register._fields.get("payment_form_id")
        if payment_form and payment_form.required:
            vals["payment_form_id"] = (
                self.env[payment_form.comodel_name].search([], limit=1).id
            )
        register = Register.create(vals)
        wizard = self._wizard(register.with_context(**ASK).action_create_payments())
        self.assertEqual(wizard.date, tomorrow)
        wizard.action_accept_suggested()
        self.assertIn(invoice.payment_state, ("paid", "in_payment"))
