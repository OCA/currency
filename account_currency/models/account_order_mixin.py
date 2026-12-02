# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import models
from odoo.tools import float_is_zero


class AccountCurrencyOrderMixin(models.AbstractModel):
    _name = "account.currency.order.mixin"
    _description = "Company-currency tax totals for orders"

    def _account_currency_order_lines(self):
        return self.order_line.filtered(lambda line: not line.display_type)

    def _account_currency_line_taxes(self, line):
        if "tax_ids" in line._fields:
            return line.tax_ids
        if "tax_id" in line._fields:
            return line.tax_id
        if "taxes_id" in line._fields:
            return line.taxes_id
        return self.env["account.tax"]

    def _account_currency_line_quantity(self, line):
        if "product_uom_qty" in line._fields:
            return line.product_uom_qty
        return line.product_qty or 0.0

    def _account_currency_stub_move_type(self):
        return "out_invoice"

    def _account_currency_document_rate(self):
        return self.currency_rate or 0.0

    def _account_currency_line_company_amounts(self, line):
        """Company base and total for one order line, matching the invoice."""
        company_currency = self.company_id.currency_id
        currency = self.currency_id
        if currency == company_currency:
            base = company_currency.round(line.price_subtotal or 0.0)
            total = company_currency.round(getattr(line, "price_total", None) or base)
            return {"base": base, "total": total}
        rate = self._account_currency_document_rate()
        if not rate:
            return {"base": 0.0, "total": 0.0}
        quantity = self._account_currency_line_quantity(line)
        stub = self.env["account.move"].new(
            {
                "company_id": self.company_id.id,
                "currency_id": currency.id,
                "move_type": self._account_currency_stub_move_type(),
                "invoice_currency_rate": rate,
            }
        )
        return stub._account_currency_company_included_line_amounts(
            line.price_unit or 0.0,
            quantity or 0.0,
            discount=getattr(line, "discount", 0.0) or 0.0,
            rate=rate,
            taxes=self._account_currency_line_taxes(line),
            product=getattr(line, "product_id", None),
        )

    def _account_currency_line_company_subtotal(self, line):
        """Same company subtotal rule as invoice ``price_subtotal_currency``."""
        return self._account_currency_line_company_amounts(line)["base"]

    def _account_currency_order_company_base_by_tax_group(self):
        """Map tax.group id → company base from per-line rounded conversion."""
        company_currency = self.company_id.currency_id
        base_by_group = {}
        included_tax_by_group = {}
        excluded_groups = set()
        total_base = 0.0
        for line in self._account_currency_order_lines():
            amounts = self._account_currency_line_company_amounts(line)
            company_subtotal = amounts["base"]
            total_base = company_currency.round(total_base + company_subtotal)
            taxes = self._account_currency_line_taxes(line)
            flat_taxes = taxes.flatten_taxes_hierarchy()
            price_included = bool(flat_taxes) and all(
                tax.price_include for tax in flat_taxes
            )
            groups = taxes.tax_group_id
            for group in groups:
                base_by_group[group.id] = company_currency.round(
                    base_by_group.get(group.id, 0.0) + company_subtotal
                )
                if price_included and len(groups) == 1:
                    included_tax_by_group[group.id] = company_currency.round(
                        included_tax_by_group.get(group.id, 0.0)
                        + amounts["total"]
                        - amounts["base"]
                    )
                else:
                    excluded_groups.add(group.id)
        return base_by_group, total_base, included_tax_by_group, excluded_groups

    def _account_currency_align_tax_totals(self, totals):
        """Force order TaxTotals company amounts to invoice-like per-line rounding.

        Sale/purchase tax engine convert then aggregate; invoices round each line
        to company currency then book. Match that so the order footer preview
        equals the invoice that will be created with the same rate.
        """
        if not totals:
            return totals
        company_currency = self.company_id.currency_id
        if not self.currency_id or self.currency_id == company_currency:
            return totals

        base_by_group, total_base, included_tax_by_group, excluded_groups = (
            self._account_currency_order_company_base_by_tax_group()
        )
        totals = dict(totals)
        subtotals = []
        tax_amount = 0.0
        base_amount = 0.0
        for subtotal in totals.get("subtotals") or []:
            subtotal = dict(subtotal)
            tax_groups = []
            subtotal_tax = 0.0
            subtotal_base = 0.0
            for group in subtotal.get("tax_groups") or []:
                group = dict(group)
                group_id = group.get("id")
                group_new_base = base_by_group.get(group_id)
                if group_new_base is None:
                    tax_groups.append(group)
                    subtotal_tax = company_currency.round(
                        subtotal_tax + (group.get("tax_amount") or 0.0)
                    )
                    subtotal_base = company_currency.round(
                        subtotal_base + (group.get("base_amount") or 0.0)
                    )
                    continue
                group_base_currency = group.get("base_amount_currency") or 0.0
                group_tax_currency = group.get("tax_amount_currency") or 0.0
                tax_ids = group.get("involved_tax_ids") or []
                percent = 0.0
                if tax_ids:
                    taxes = self.env["account.tax"].browse(tax_ids)
                    taxes = taxes.flatten_taxes_hierarchy()
                    percent = (
                        sum(tax.amount for tax in taxes if tax.amount_type == "percent")
                        / 100.0
                    )
                if not percent and group_base_currency:
                    percent = group_tax_currency / group_base_currency
                elif not percent and group.get("base_amount"):
                    percent = (group.get("tax_amount") or 0.0) / group["base_amount"]
                if (
                    group_id in included_tax_by_group
                    and group_id not in excluded_groups
                ):
                    group_tax = included_tax_by_group[group_id]
                else:
                    group_tax = company_currency.round(group_new_base * percent)
                group["base_amount"] = group_new_base
                group["tax_amount"] = group_tax
                if group.get("display_base_amount") not in (None, False):
                    group["display_base_amount"] = group_new_base
                tax_groups.append(group)
                subtotal_tax = company_currency.round(subtotal_tax + group_tax)
                subtotal_base = company_currency.round(subtotal_base + group_new_base)
            subtotal["tax_groups"] = tax_groups
            subtotal["base_amount"] = subtotal_base or total_base
            subtotal["tax_amount"] = subtotal_tax
            subtotals.append(subtotal)
            tax_amount = company_currency.round(tax_amount + subtotal_tax)
            base_amount = company_currency.round(base_amount + subtotal_base)

        if float_is_zero(base_amount, precision_rounding=company_currency.rounding):
            base_amount = total_base
        else:
            # Keep untaxed lines in the company base (tax groups omit them).
            base_amount = total_base

        totals["subtotals"] = subtotals
        totals["base_amount"] = base_amount
        totals["tax_amount"] = tax_amount
        totals["total_amount"] = company_currency.round(base_amount + tax_amount)
        totals["display_in_company_currency"] = True
        totals["currency_name"] = self.currency_id.name
        totals["company_currency_name"] = company_currency.name
        if not totals.get("company_currency_id"):
            totals["company_currency_id"] = company_currency.id
        return totals
