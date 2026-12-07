# Copyright 2017 Comunitea
# Copyright 2019 Brainbean Apps (https://brainbeanapps.com)
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from datetime import date
from unittest import mock

from dateutil.relativedelta import relativedelta
from freezegun import freeze_time

from odoo import fields
from odoo.tests import new_test_user, tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon

_module_ns = "odoo.addons.currency_rate_update"
_file_ns = _module_ns + ".models.res_currency_rate_provider_ECB"
_ECB_provider_class = _file_ns + ".ResCurrencyRateProviderECB"


@tagged("post_install", "-at_install")
class TestCurrencyRateUpdate(AccountTestInvoicingCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        cls.Company = cls.env["res.company"]
        cls.CurrencyRate = cls.env["res.currency.rate"]
        cls.CurrencyRateProvider = cls.env["res.currency.rate.provider"]

        cls.today = fields.Date.today()
        cls.eur_currency = cls.env.ref("base.EUR")
        cls.usd_currency = cls.env.ref("base.USD")
        cls.chf_currency = cls.env.ref("base.CHF")
        cls.company = cls.Company.create(
            {"name": "Test company", "currency_id": cls.eur_currency.id}
        )
        cls.env.user.company_ids += cls.company
        cls.env.user.company_id = cls.company
        cls.ecb_provider = cls.CurrencyRateProvider.create(
            {
                "service": "ECB",
                "currency_ids": [
                    (4, cls.usd_currency.id),
                    (4, cls.env.user.company_id.currency_id.id),
                ],
            }
        )
        cls.CurrencyRate.search([]).unlink()

    def test_supported_currencies_ECB(self):
        self.ecb_provider._get_supported_currencies()

    def test_error_ECB(self):
        with mock.patch(_ECB_provider_class + "._obtain_rates", return_value=None):
            self.ecb_provider._update(self.today, self.today)

    def test_error_logged_for_accountant(self):
        """An accountant can only read providers: a failed update by them is
        still logged on the provider, without an access error."""
        accountant = new_test_user(
            self.env,
            login="rate_update_accountant",
            groups="account.group_account_manager",
            company_id=self.company.id,
            company_ids=[(6, 0, self.company.ids)],
        )
        with (
            mock.patch(
                _ECB_provider_class + "._obtain_rates",
                side_effect=ConnectionError("Service unavailable"),
            ),
            self.assertLogs(
                "odoo.addons.currency_rate_update.models.res_currency_rate_provider",
                level="WARNING",
            ) as logs,
        ):
            self.ecb_provider.with_user(accountant)._update(self.today, self.today)
        self.assertIn("failed to obtain data", logs.output[0])
        message = self.ecb_provider.message_ids.filtered(
            lambda m: m.subject == "Currency Rate Provider Failure"
        )
        self.assertEqual(len(message), 1)
        self.assertIn("Service unavailable", message.body)
        self.assertEqual(message.author_id, accountant.partner_id)

    def test_update_ECB_today(self):
        """No checks are made since today may not be a banking day"""
        self.ecb_provider._update(self.today, self.today)
        self.CurrencyRate.search([("currency_id", "=", self.usd_currency.id)]).unlink()

    def test_update_ECB_month(self):
        self.ecb_provider._update(self.today - relativedelta(months=1), self.today)

        rates = self.CurrencyRate.search(
            [("currency_id", "=", self.usd_currency.id)], limit=1
        )
        self.assertTrue(rates)

        self.CurrencyRate.search([("currency_id", "=", self.usd_currency.id)]).unlink()

    def test_update_ECB_year(self):
        self.ecb_provider._update(self.today - relativedelta(years=1), self.today)

        rates = self.CurrencyRate.search(
            [("currency_id", "=", self.usd_currency.id)], limit=1
        )
        self.assertTrue(rates)

        self.CurrencyRate.search([("currency_id", "=", self.usd_currency.id)]).unlink()

    def test_update_ECB_scheduled(self):
        self.ecb_provider.interval_type = "days"
        self.ecb_provider.interval_number = 14
        self.ecb_provider.next_run = self.today - relativedelta(days=1)
        self.ecb_provider._scheduled_update()

        rates = self.CurrencyRate.search(
            [("currency_id", "=", self.usd_currency.id)], limit=1
        )
        self.assertTrue(rates)

        self.CurrencyRate.search([("currency_id", "=", self.usd_currency.id)]).unlink()

    def test_update_ECB_no_base_update(self):
        self.ecb_provider.interval_type = "days"
        self.ecb_provider.interval_number = 14
        self.ecb_provider.next_run = self.today - relativedelta(days=1)
        self.ecb_provider._scheduled_update()

        rates = self.CurrencyRate.search(
            [
                ("company_id", "=", self.company.id),
                ("currency_id", "in", [self.usd_currency.id, self.eur_currency.id]),
            ],
            limit=1,
        )
        self.assertTrue(rates)

        self.CurrencyRate.search([("company_id", "=", self.company.id)]).unlink()

    def test_update_ECB_sequence(self):
        self.ecb_provider.interval_type = "days"
        self.ecb_provider.interval_number = 2
        self.ecb_provider.last_successful_run = None
        self.ecb_provider.next_run = date(2019, 4, 1)

        self.ecb_provider._scheduled_update()
        self.assertEqual(self.ecb_provider.last_successful_run, date(2019, 4, 1))
        self.assertEqual(self.ecb_provider.next_run, date(2019, 4, 3))
        rates = self.CurrencyRate.search(
            [
                ("company_id", "=", self.company.id),
                ("currency_id", "=", self.usd_currency.id),
            ]
        )
        self.assertEqual(len(rates), 1)

        self.ecb_provider._scheduled_update()
        self.assertEqual(self.ecb_provider.last_successful_run, date(2019, 4, 3))
        self.assertEqual(self.ecb_provider.next_run, date(2019, 4, 5))
        rates = self.CurrencyRate.search(
            [
                ("company_id", "=", self.company.id),
                ("currency_id", "=", self.usd_currency.id),
            ]
        )
        self.assertEqual(len(rates), 2)

        self.CurrencyRate.search([("company_id", "=", self.company.id)]).unlink()

    def test_update_ECB_weekend(self):
        self.ecb_provider.interval_type = "days"
        self.ecb_provider.interval_number = 2
        self.ecb_provider.last_successful_run = None
        self.ecb_provider.next_run = date(2019, 7, 1)

        self.ecb_provider._scheduled_update()
        self.ecb_provider._scheduled_update()
        self.ecb_provider._scheduled_update()
        self.ecb_provider._scheduled_update()
        self.ecb_provider._scheduled_update()

        self.assertEqual(self.ecb_provider.last_successful_run, date(2019, 7, 5))
        self.assertEqual(self.ecb_provider.next_run, date(2019, 7, 7))

        self.ecb_provider._scheduled_update()
        self.ecb_provider._scheduled_update()

        self.assertEqual(self.ecb_provider.last_successful_run, date(2019, 7, 5))
        self.assertEqual(self.ecb_provider.next_run, date(2019, 7, 7))

    @freeze_time("2022-04-19 22:00")
    def test_update_ECB_with_daily(self):
        self.ecb_provider.interval_type = "days"
        self.ecb_provider.interval_number = 1
        # Setting last_successful_run a date more than 90 days prior to the freeze_time
        # date, to make sure that the rates are taken from '/eurofxref-hist.xml'.
        self.ecb_provider.last_successful_run = date(2021, 4, 19)

        self.ecb_provider._scheduled_update()

        self.assertEqual(self.ecb_provider.last_successful_run, date(2022, 4, 19))

    def test_foreign_base_currency(self):
        self.company.currency_id = self.chf_currency
        self.test_update_ECB_today()
        self.test_update_ECB_month()
        self.test_update_ECB_year()
        self.test_update_ECB_scheduled()
        self.test_update_ECB_no_base_update()
        self.test_update_ECB_sequence()
        self.test_update_ECB_weekend()
        self.company.currency_id = self.eur_currency
