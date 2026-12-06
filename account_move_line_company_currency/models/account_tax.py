# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, models


class AccountTax(models.Model):
    _inherit = "account.tax"

    @api.model
    def _account_currency_convert_fixed_taxes(self, taxes_computation, rate):
        """Convert fixed tax amounts from document to company currency.

        The computation is done with the company price, so percent taxes are
        already in company currency. Fixed taxes are amounts of the document
        currency and still need the document rate.
        """
        if not rate:
            return taxes_computation
        for tax_data in taxes_computation["taxes_data"]:
            if tax_data["tax"].amount_type != "fixed":
                continue
            tax_amount = tax_data["tax_amount"]
            converted = tax_amount / rate
            delta = converted - tax_amount
            tax_data["tax_amount"] = converted
            if tax_data.get("price_include"):
                tax_data["base_amount"] -= delta
                taxes_computation["total_excluded"] -= delta
            else:
                taxes_computation["total_included"] += delta
        return taxes_computation

    @api.model
    def _add_tax_details_in_base_line(self, base_line, company, rounding_method=None):
        company_pu = base_line.get("account_currency_company_price_unit")
        if company_pu is not None and any(
            tax.amount_type == "fixed"
            for tax in base_line["tax_ids"].flatten_taxes_hierarchy()
        ):
            # Fixed taxes must be applied before the percent taxes that depend
            # on them. Let the native computation handle the whole line.
            return super()._add_tax_details_in_base_line(
                base_line, company, rounding_method=rounding_method
            )
        super()._add_tax_details_in_base_line(
            base_line, company, rounding_method=rounding_method
        )
        if company_pu is None:
            return
        rounding_method = rounding_method or company.tax_calculation_rounding_method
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
        self._account_currency_convert_fixed_taxes(
            taxes_computation, base_line.get("rate") or 0.0
        )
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
