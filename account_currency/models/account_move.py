# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models
from odoo.tools import float_compare, float_round


class AccountMove(models.Model):
    _inherit = "account.move"

    invoice_currency_rate = fields.Float(recursive=True)
    inverse_currency_rate = fields.Float(
        compute="_compute_inverse_currency_rate",
        inverse="_inverse_inverse_currency_rate",
        store=True,
        readonly=False,
    )
    currency_rate_outdated = fields.Boolean(
        compute="_compute_currency_rate_outdated",
    )
    lines_with_rate_difference = fields.Boolean(
        compute="_compute_lines_with_rate_difference",
    )

    @api.depends(
        "state",
        "move_type",
        "currency_id",
        "company_currency_id",
        "invoice_currency_rate",
        "expected_currency_rate",
        "invoice_date",
        "reversed_entry_id",
        "reversed_entry_id.invoice_currency_rate",
        "reversed_entry_id.currency_id",
    )
    def _compute_currency_rate_outdated(self):
        for move in self:
            if (
                move.state != "draft"
                or move.move_type == "entry"
                or not move.currency_id
                or move.currency_id == move.company_currency_id
            ):
                move.currency_rate_outdated = False
                continue
            if move._refund_keeps_origin_currency_rate():
                move.currency_rate_outdated = bool(
                    float_compare(
                        move.invoice_currency_rate,
                        move.reversed_entry_id.invoice_currency_rate,
                        precision_digits=6,
                    )
                )
                continue
            move.currency_rate_outdated = bool(
                float_compare(
                    move.invoice_currency_rate,
                    move.expected_currency_rate,
                    precision_digits=6,
                )
            )

    @api.depends(
        "currency_id",
        "company_currency_id",
        "company_id",
        "invoice_date",
        "move_type",
        "reversed_entry_id",
        "reversed_entry_id.invoice_currency_rate",
        "reversed_entry_id.currency_id",
    )
    def _compute_invoice_currency_rate(self):
        # Credit notes keep the origin invoice rate. Exclude them from the
        # core compute: writing the expected rate first invalidates
        # `line_ids.currency_rate`, which resyncs the move lines with the
        # rate of the day and leaves the credit note unbalanced when that
        # rate differs from the origin invoice rate.
        refunds = self._refund_moves_keeping_origin_rate().filtered(
            lambda move: move.reversed_entry_id.invoice_currency_rate
        )
        others = self - refunds
        res = (
            super(AccountMove, others)._compute_invoice_currency_rate()
            if others
            else None
        )
        for move in refunds:
            move.invoice_currency_rate = move.reversed_entry_id.invoice_currency_rate
        for move in others:
            if (
                not move.is_invoice(include_receipts=True)
                or not move.currency_id
                or move.currency_id == move.company_currency_id
                or move.invoice_currency_rate > 0
            ):
                continue
            rate = move._get_expected_currency_rate_at(
                move._get_invoice_currency_rate_date()
            )
            if rate > 0:
                move.invoice_currency_rate = rate
        return res

    @api.depends(
        "currency_id",
        "company_id",
        "company_currency_id",
        "invoice_currency_rate",
    )
    def _compute_inverse_currency_rate(self):
        for move in self:
            if not move.currency_id or not move.company_id:
                move.inverse_currency_rate = 0.0
                continue
            if move.currency_id == move.company_currency_id:
                move.inverse_currency_rate = 1.0
                continue
            rate = move.invoice_currency_rate or 0.0
            move.inverse_currency_rate = (1.0 / rate) if rate else 0.0

    def _inverse_inverse_currency_rate(self):
        # The document rate is applied in write(), after the invoice line
        # sync. Doing it here is overwritten when that sync restores the
        # previous rate.
        return

    def _account_currency_apply_inverse_rate(self):
        for move in self:
            if (
                not move.currency_id
                or not move.company_currency_id
                or move.currency_id == move.company_currency_id
            ):
                continue
            inverse = move.inverse_currency_rate or 0.0
            if not inverse:
                continue
            rate = 1.0 / inverse
            if not float_compare(move.invoice_currency_rate, rate, precision_digits=12):
                continue
            move.invoice_currency_rate = rate

    @api.depends("line_ids.has_rate_difference")
    def _compute_lines_with_rate_difference(self):
        for move in self:
            move.lines_with_rate_difference = any(
                move.invoice_line_ids.mapped("has_rate_difference")
            )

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
                totals["display_in_company_currency"] = bool(
                    move.currency_id
                    and company_currency
                    and move.currency_id != company_currency
                )
                if move.currency_id:
                    totals["currency_name"] = move.currency_id.name
                if company_currency:
                    totals["company_currency_name"] = company_currency.name
                if company_currency and not totals.get("company_currency_id"):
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

    @api.constrains("invoice_currency_rate")
    def _check_invoice_currency_rate(self):
        moves = self.filtered(lambda move: move.state != "draft")
        if moves:
            return super(AccountMove, moves)._check_invoice_currency_rate()

    @api.model_create_multi
    def create(self, vals_list):
        vals_list = [
            self._account_currency_drop_invalid_invoice_currency_rate_from_vals(
                dict(vals)
            )
            for vals in vals_list
        ]
        records = super().create(vals_list)
        records._account_currency_ensure_draft_invoice_currency_rate()
        records._refund_lock_rate_if_needed()
        return records

    def write(self, vals):
        inverse_edit = "inverse_currency_rate" in vals
        vals = self._account_currency_drop_invalid_invoice_currency_rate_from_vals(vals)
        res = super().write(vals)
        if inverse_edit:
            self._account_currency_apply_inverse_rate()
        self._account_currency_ensure_draft_invoice_currency_rate()
        if not self.env.context.get("refund_skip_rate_lock") and {
            "invoice_date",
            "date",
            "currency_id",
            "reversed_entry_id",
        } & set(vals):
            self._refund_lock_rate_if_needed()
        return res

    def refresh_invoice_currency_rate(self):
        refunds = self._refund_moves_keeping_origin_rate()
        others = self - refunds
        res = None
        if others:
            res = super(AccountMove, others).refresh_invoice_currency_rate()
        refunds._refund_lock_invoice_currency_rate()
        return res

    @api.model
    def _account_currency_drop_invalid_invoice_currency_rate_from_vals(self, vals):
        if vals.get("invoice_currency_rate", 1) > 0:
            return vals
        if "invoice_currency_rate" not in vals:
            return vals
        if not self or all(move.state == "draft" for move in self):
            vals = dict(vals)
            vals.pop("invoice_currency_rate", None)
        return vals

    def _account_currency_ensure_draft_invoice_currency_rate(self):
        moves = self.filtered(
            lambda move: move.state == "draft"
            and move.is_invoice(include_receipts=True)
            and move.currency_id
            and move.company_id
            and move.currency_id != move.company_currency_id
            and move.invoice_currency_rate <= 0
        )
        for move in moves:
            rate = move._get_expected_currency_rate_at(
                move._get_invoice_currency_rate_date()
            )
            if rate > 0:
                move.invoice_currency_rate = rate

    def _refund_moves_keeping_origin_rate(self):
        return self.filtered(
            lambda move: move.move_type == "out_refund"
            and move.reversed_entry_id
            and move.currency_id != move.company_currency_id
            and move.reversed_entry_id.currency_id == move.currency_id
        )

    def _refund_lock_rate_if_needed(self):
        self._refund_moves_keeping_origin_rate()._refund_lock_invoice_currency_rate()

    def _refund_keeps_origin_currency_rate(self):
        """Credit notes keep the origin invoice rate even on a later date."""
        self.ensure_one()
        origin = self.reversed_entry_id
        return bool(
            self.move_type == "out_refund"
            and origin
            and self.currency_id
            and self.currency_id != self.company_currency_id
            and origin.currency_id == self.currency_id
            and origin.invoice_currency_rate
        )

    def _refund_lock_invoice_currency_rate(self):
        for move in self:
            origin = move.reversed_entry_id
            if (
                move.move_type != "out_refund"
                or not origin
                or move.currency_id == move.company_currency_id
                or origin.currency_id != move.currency_id
                or not origin.invoice_currency_rate
            ):
                continue
            origin_rate = origin.invoice_currency_rate
            if not float_compare(
                move.invoice_currency_rate,
                origin_rate,
                precision_digits=6,
            ):
                continue
            with move.env.protecting([move._fields["invoice_currency_rate"]], move):
                move.with_context(
                    check_move_validity=False,
                    refund_skip_rate_lock=True,
                ).write({"invoice_currency_rate": origin_rate})
            move.invalidate_recordset(["inverse_currency_rate"])

    def _refund_to_company_abs_amount(self):
        self.ensure_one()
        if (
            self.move_type == "out_refund"
            and self.reversed_entry_id
            and self.currency_id != self.company_currency_id
        ):
            return self._refund_company_abs_amount_from_origin()
        lines = self.line_ids.filtered(
            lambda line: line.display_type
            in ("product", "tax", "rounding", "global_discount", "discount")
        )
        if lines:
            return abs(sum(lines.mapped("balance")))
        rp_lines = self.line_ids.filtered(
            lambda line: line.account_id.account_type
            in ("asset_receivable", "liability_payable")
        )
        if rp_lines:
            return abs(sum(rp_lines.mapped("balance")))
        return abs(self.amount_total_signed)

    def _refund_company_abs_amount_from_origin(self):
        self.ensure_one()
        origin = self.reversed_entry_id
        company_cur = self.company_currency_id
        origin_total = abs(origin.amount_total)
        origin_company = origin._refund_to_company_abs_amount()
        if (
            self.currency_id == origin.currency_id
            and not self.currency_id.is_zero(origin_total)
            and not company_cur.is_zero(origin_company)
        ):
            ratio = abs(self.amount_total) / origin_total
            return company_cur.round(origin_company * ratio)
        origin_date = (
            origin.invoice_date or origin.date or fields.Date.context_today(self)
        )
        return company_cur.round(
            self.currency_id._convert(
                abs(self.amount_total),
                company_cur,
                self.company_id,
                origin_date,
            )
        )

    def _refund_to_company_abs_untaxed_amount(self):
        self.ensure_one()
        lines = self.line_ids.filtered(
            lambda line: line.display_type in ("product", "global_discount", "discount")
            or (line.display_type == "rounding" and not line.tax_repartition_line_id)
        )
        if lines:
            return abs(sum(lines.mapped("balance")))
        return abs(self.amount_untaxed_signed)

    def _refund_document_base_amount(self, line):
        qty = abs(line.quantity or 0.0)
        discount_factor = 1.0 - (line.discount or 0.0) / 100.0
        return qty * (line.price_unit or 0.0) * discount_factor

    def _refund_company_subtotal_unrounded_from_origin_line(self, line):
        raw_base = self._refund_document_base_amount(line)
        if line.currency_id == line.company_currency_id:
            return raw_base
        date = (
            line.move_id.invoice_date
            or line.move_id.date
            or fields.Date.context_today(self)
        )
        return line.currency_id._convert(
            raw_base,
            line.company_currency_id,
            line.company_id,
            date,
            round=False,
        )

    def _refund_company_price_unit_from_origin_line(self, line):
        if line.currency_id == line.company_currency_id:
            return line.price_unit
        qty = abs(line.quantity or 0.0)
        discount_factor = 1.0 - (line.discount or 0.0) / 100.0
        prec = self.env["decimal.precision"].precision_get("Product Price")
        if qty and discount_factor > 0.0 and line.balance:
            return float_round(
                abs(line.balance) / qty / discount_factor, precision_digits=prec
            )
        if line.price_unit_company_currency:
            return line.price_unit_company_currency
        if not qty:
            return line.price_unit_company_currency or 0.0
        if discount_factor <= 0.0:
            return 0.0
        subtotal = self._refund_company_subtotal_unrounded_from_origin_line(line)
        return float_round(subtotal / discount_factor / qty, precision_digits=prec)

    def _refund_find_origin_product_line(self, credit_line):
        self.ensure_one()
        origin = self.reversed_entry_id
        if not origin:
            return self.env["account.move.line"]
        origin_products = origin.invoice_line_ids.filtered(
            lambda origin_line: origin_line.display_type == "product"
        )
        price_prec = self.env["decimal.precision"].precision_get("Product Price")
        qty_prec = self.env["decimal.precision"].precision_get(
            "Product Unit of Measure"
        )

        def _same_price(origin_line):
            return not float_compare(
                origin_line.price_unit or 0.0,
                credit_line.price_unit or 0.0,
                precision_digits=price_prec,
            )

        def _same_qty(origin_line):
            return not float_compare(
                abs(origin_line.quantity or 0.0),
                abs(credit_line.quantity or 0.0),
                precision_digits=qty_prec,
            )

        def _same_taxes(origin_line):
            return tuple(sorted(origin_line.tax_ids.ids)) == tuple(
                sorted(credit_line.tax_ids.ids)
            )

        candidates = origin_products.filtered(
            lambda origin_line: _same_taxes(origin_line)
            and _same_price(origin_line)
            and _same_qty(origin_line)
        )
        if len(candidates) == 1:
            return candidates
        if len(candidates) > 1:
            same_name = candidates.filtered(
                lambda origin_line: (origin_line.name or "") == (credit_line.name or "")
            )
            if len(same_name) == 1:
                return same_name
            same_seq = candidates.filtered(
                lambda origin_line: origin_line.sequence == credit_line.sequence
            )
            return same_seq[:1] or same_name[:1] or candidates[:1]
        candidates = origin_products.filtered(
            lambda origin_line: _same_taxes(origin_line) and _same_price(origin_line)
        )
        if len(candidates) == 1:
            return candidates
        if candidates:
            same_seq = candidates.filtered(
                lambda origin_line: origin_line.sequence == credit_line.sequence
            )
            return same_seq[:1] or candidates[:1]
        return self.env["account.move.line"]

    def _refund_company_subtotal_from_origin_line(self, line):
        if line.currency_id == line.company_currency_id:
            return abs(line.price_subtotal)
        return abs(line.balance)

    def _refund_company_price_unit_from_refund_line(self, origin_line, credit_line):
        origin_pu = self._refund_company_price_unit_from_origin_line(origin_line)
        origin_currency = origin_line.currency_id
        if origin_currency.is_zero(origin_line.price_unit):
            return origin_pu
        if credit_line.currency_id != origin_currency:
            return origin_pu
        if not float_compare(
            origin_line.price_unit,
            credit_line.price_unit,
            precision_rounding=origin_currency.rounding,
        ):
            return origin_pu
        return origin_pu * (credit_line.price_unit / origin_line.price_unit)

    def _account_currency_company_price_unit_from_foreign_unit(
        self, price_unit, rate=None
    ):
        """Round foreign unit price to company currency like a company-currency
        document.

        ``pu_bs = round(pu_usd / invoice_currency_rate, Product Price)`` so the
        same list-price unit converted at the invoice rate matches a VES invoice.
        """
        self.ensure_one()
        if self.currency_id == self.company_currency_id:
            return price_unit or 0.0
        rate = rate if rate is not None else (self.invoice_currency_rate or 0.0)
        if not rate:
            return 0.0
        prec = self.env["decimal.precision"].precision_get("Product Price")
        return float_round((price_unit or 0.0) / rate, precision_digits=prec)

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
        company_pu = self._account_currency_company_price_unit_from_foreign_unit(
            price_unit, rate=rate
        )
        discount_factor = 1.0 - ((discount or 0.0) / 100.0)
        gross = company.round(company_pu * (quantity or 0.0) * discount_factor)
        tax_records = taxes or self.env["account.tax"]
        if not any(tax.price_include for tax in tax_records.flatten_taxes_hierarchy()):
            return {"base": gross, "total": gross}
        details = tax_records._get_tax_details(
            price_unit=company_pu * discount_factor,
            quantity=quantity or 0.0,
            precision_rounding=company.rounding,
            rounding_method=self.company_id.tax_calculation_rounding_method,
            product=product,
        )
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
            elif (
                self.move_type in ("out_refund", "in_refund") and self.reversed_entry_id
            ):
                origin_line = self._refund_find_origin_product_line(product_line)
                if origin_line:
                    company_pu = self._refund_company_price_unit_from_refund_line(
                        origin_line, product_line
                    )
                    origin_subtotal = abs(origin_line.balance or 0.0)
                    if origin_line.quantity:
                        company_total = self.company_currency_id.round(
                            origin_subtotal
                            * ((product_line.quantity or 0.0) / origin_line.quantity)
                        )
                    else:
                        company_total = self.company_currency_id.round(origin_subtotal)
                    base_line["account_currency_company_total_excluded"] = company_total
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
