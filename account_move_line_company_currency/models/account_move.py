# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models
from odoo.tools import float_compare

from .view_labels import apply_company_currency_labels


class AccountMove(models.Model):
    _inherit = "account.move"

    lines_with_rate_difference = fields.Boolean(
        compute="_compute_lines_with_rate_difference",
    )
    @api.depends("line_ids.has_rate_difference")
    def _compute_lines_with_rate_difference(self):
        for move in self:
            move.lines_with_rate_difference = any(
                move.invoice_line_ids.mapped("has_rate_difference")
            )

    @api.model
    @api.readonly
    def get_views(self, views, options=None):
        res = super().get_views(views, options)
        return apply_company_currency_labels(self.env, res)

    @api.depends_context("lang")
    @api.depends(
        "invoice_line_ids.currency_rate",
        "invoice_line_ids.tax_base_amount",
        "invoice_line_ids.tax_line_id",
        "invoice_line_ids.price_total",
        "invoice_line_ids.price_subtotal",
        "invoice_payment_term_id",
        "partner_id",
        "currency_id",
        "invoice_line_ids.product_id",
    )
    def _compute_tax_totals(self):
        res = super()._compute_tax_totals()
        for move in self:
            if not move.tax_totals:
                continue
            totals = dict(move.tax_totals)
            if (
                move.currency_id
                and move.company_currency_id
                and move.currency_id != move.company_currency_id
            ):
                totals["same_tax_base"] = False
                company_currency = move.company_currency_id
                totals["display_in_company_currency"] = True
                totals["currency_name"] = move.currency_id.name
                totals["company_currency_name"] = company_currency.name
                if not totals.get("company_currency_id"):
                    totals["company_currency_id"] = company_currency.id
                for subtotal in totals.get("subtotals", []):
                    for tax_group in subtotal.get("tax_groups", []):
                        if tax_group.get("display_base_amount_currency") is False:
                            tax_group["display_base_amount_currency"] = tax_group.get(
                                "base_amount_currency", 0.0
                            )
                        if tax_group.get("display_base_amount") in (False, None):
                            tax_group["display_base_amount"] = tax_group.get(
                                "base_amount", 0.0
                            )
                move.tax_totals = totals
        return res











    def _account_currency_company_price_unit_from_foreign_unit(
        self, price_unit, rate=None
    ):
        """Round the document unit price to company currency like a native
        company-currency document.

        ``company_unit = round(document_unit / invoice_currency_rate, Product
        Price)`` so the same list-price unit converted at the invoice rate
        matches a company-currency document.
        """
        self.ensure_one()
        if self.currency_id == self.company_currency_id:
            return price_unit or 0.0
        rate = rate if rate is not None else (self.invoice_currency_rate or 0.0)
        if not rate:
            return 0.0
        return self.company_currency_id._account_currency_round_price(
            (price_unit or 0.0) / rate
        )

    def _account_currency_company_line_subtotal_from_foreign_unit(
        self, price_unit, quantity, discount=0.0, rate=None, taxes=None
    ):
        """Company subtotal from rounded company unit price."""
        return self._account_currency_company_included_line_amounts(
            price_unit,
            quantity,
            discount=discount,
            rate=rate,
            taxes=taxes,
        )["base"]

    def _account_currency_company_included_line_amounts(
        self, price_unit, quantity, discount=0.0, rate=None, taxes=None, product=None
    ):
        """Company base and total for one foreign unit price.

        A price-included tax is already inside the unit. The company total is
        that unit converted at the invoice rate. The base is what a document in
        company currency would book for the same unit, so the tax is not added
        a second time.
        """
        self.ensure_one()
        company = self.company_currency_id
        tax_records = taxes or self.env["account.tax"]
        flat_taxes = tax_records.flatten_taxes_hierarchy()
        if (
            rate
            and float_compare(rate, 1.0, precision_digits=12)
            and any(tax.amount_type == "fixed" for tax in flat_taxes)
        ):
            # Native order for fixed taxes: compute in document currency and
            # convert the result, so fixed taxes feed the following percent
            # taxes (and include_base_amount) before the conversion.
            discount_factor = 1.0 - ((discount or 0.0) / 100.0)
            details = tax_records._get_tax_details(
                price_unit=(price_unit or 0.0) * discount_factor,
                quantity=quantity or 0.0,
                precision_rounding=self.currency_id.rounding,
                rounding_method=self.company_id.tax_calculation_rounding_method,
                product=product,
            )
            return {
                "base": company.round(details["total_excluded"] / rate),
                "total": company.round(details["total_included"] / rate),
            }
        company_pu = self._account_currency_company_price_unit_from_foreign_unit(
            price_unit, rate=rate
        )
        discount_factor = 1.0 - ((discount or 0.0) / 100.0)
        gross = company.round(company_pu * (quantity or 0.0) * discount_factor)
        if not any(tax.price_include for tax in flat_taxes):
            return {"base": gross, "total": gross}
        details = tax_records._get_tax_details(
            price_unit=company_pu * discount_factor,
            quantity=quantity or 0.0,
            precision_rounding=company.rounding,
            rounding_method=self.company_id.tax_calculation_rounding_method,
            product=product,
        )
        details = tax_records._account_currency_convert_fixed_taxes(details, rate)
        return {
            "base": company.round(details["total_excluded"]),
            "total": company.round(details["total_included"]),
        }

    def _account_currency_manual_tax_amounts_active(self):
        """Whether a tax line keeps a manually typed amount.

        Localizations that allow editing tax amounts override this hook.
        """
        return False

    def _account_currency_reapply_rate_from_prices(self):
        """Recompute taxes from the lines when only the rate changes.

        Odoo keeps the foreign tax and sets the company amount to
        ``foreign_tax / rate``. With extra price decimals that is not the
        percent of the company base. Recomputing from the prices keeps the
        foreign tax and applies the percent to the company base. A tax amount
        typed by hand stays on Odoo's path.
        """
        self.ensure_one()
        if not self.currency_id or self.currency_id == self.company_currency_id:
            return False
        return not self._account_currency_manual_tax_amounts_active()

    def _get_rounded_base_and_tax_lines(self, round_from_tax_lines=True):
        if (
            round_from_tax_lines == "reapply_currency_rate"
            and self._account_currency_reapply_rate_from_prices()
        ):
            round_from_tax_lines = False
        return super()._get_rounded_base_and_tax_lines(
            round_from_tax_lines=round_from_tax_lines
        )

    def _prepare_product_base_line_for_taxes_computation(self, product_line):
        base_line = super()._prepare_product_base_line_for_taxes_computation(
            product_line
        )
        self._account_currency_apply_rounded_foreign_price_unit(product_line, base_line)
        if (
            self.is_invoice(include_receipts=True)
            and self.currency_id != self.company_currency_id
            and product_line.display_type in ("product", "cogs")
            and not self.env.context.get("account_currency_unrounded_tax_base")
        ):
            company_pu = None
            if (
                product_line.manually_price_unit_company_currency
                and product_line.price_unit_company_currency
            ):
                company_pu = product_line.price_unit_company_currency
            if company_pu is None:
                company_pu = (
                    self._account_currency_company_price_unit_from_foreign_unit(
                        product_line.price_unit or 0.0
                    )
                )
            base_line["account_currency_company_price_unit"] = company_pu
        return base_line

    def _account_currency_apply_rounded_foreign_price_unit(
        self, product_line, base_line
    ):
        """Keep foreign (USD) subtotal currency-rounded for document amounts.

        Company amounts use ``account_currency_company_price_unit`` instead of
        dividing the foreign subtotal by the rate.
        """
        if self.env.context.get("account_currency_unrounded_tax_base"):
            return
        if not self.is_invoice(include_receipts=True):
            return
        if self.currency_id == self.company_currency_id:
            return
        if product_line.display_type not in ("product", "cogs"):
            return
        currency = base_line.get("currency_id") or self.currency_id
        quantity = base_line.get("quantity") or 0.0
        discount_factor = 1.0 - ((base_line.get("discount") or 0.0) / 100.0)
        if not quantity or discount_factor <= 0.0:
            return
        foreign_subtotal = currency.round(
            (product_line.price_unit or 0.0) * quantity * discount_factor
        )
        base_line["price_unit"] = foreign_subtotal / quantity / discount_factor
