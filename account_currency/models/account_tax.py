# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, models


class AccountTax(models.Model):
    _inherit = "account.tax"

    @api.model
    def _add_tax_details_in_base_line(self, base_line, company, rounding_method=None):
        super()._add_tax_details_in_base_line(
            base_line, company, rounding_method=rounding_method
        )
        company_pu = base_line.get("account_currency_company_price_unit")
        forced_excluded = base_line.get("account_currency_company_total_excluded")
        if company_pu is None and forced_excluded is None:
            return
        rounding_method = rounding_method or company.tax_calculation_rounding_method
        if forced_excluded is not None:
            price_unit_after_discount = forced_excluded
            quantity_for_tax = 1.0
        else:
            price_unit_after_discount = company_pu * (
                1 - ((base_line.get("discount") or 0.0) / 100.0)
            )
            quantity_for_tax = base_line["quantity"]
        taxes_computation = base_line["tax_ids"]._get_tax_details(
            price_unit=price_unit_after_discount,
            quantity=quantity_for_tax,
            precision_rounding=company.currency_id.rounding,
            rounding_method=rounding_method,
            product=base_line["product_id"],
            product_uom=base_line["product_uom_id"],
            special_mode=base_line["special_mode"],
            manual_tax_amounts=base_line["manual_tax_amounts"],
            filter_tax_function=base_line["filter_tax_function"],
        )
        if forced_excluded is not None:
            # Keep the forced company base; only tax amounts come from computation.
            taxes_computation = dict(taxes_computation)
            tax_total = sum(
                tax_data["tax_amount"] for tax_data in taxes_computation["taxes_data"]
            )
            taxes_computation["total_excluded"] = forced_excluded
            taxes_computation["total_included"] = company.currency_id.round(
                forced_excluded + tax_total
            )
            for tax_data in taxes_computation["taxes_data"]:
                tax_data["base_amount"] = forced_excluded
        tax_details = base_line["tax_details"]
        tax_details["raw_total_excluded"] = taxes_computation["total_excluded"]
        tax_details["raw_total_included"] = taxes_computation["total_included"]
        if rounding_method == "round_per_line":
            tax_details["raw_total_excluded"] = company.currency_id.round(
                tax_details["raw_total_excluded"]
            )
            tax_details["raw_total_included"] = company.currency_id.round(
                tax_details["raw_total_included"]
            )
        for tax_data_company, tax_data in zip(
            taxes_computation["taxes_data"],
            tax_details["taxes_data"],
            strict=False,
        ):
            tax_amount = tax_data_company["tax_amount"]
            base_amount = tax_data_company["base_amount"]
            if rounding_method == "round_per_line":
                tax_amount = company.currency_id.round(tax_amount)
                base_amount = company.currency_id.round(base_amount)
            tax_data["raw_tax_amount"] = tax_amount
            tax_data["raw_base_amount"] = base_amount
