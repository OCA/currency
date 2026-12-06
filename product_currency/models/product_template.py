from odoo import api, fields, models
from odoo.exceptions import UserError


class ProductTemplate(models.Model):
    _inherit = "product.template"

    sale_price_currency_id = fields.Many2one(
        "res.currency",
        "Sales Price Currency",
        default=lambda self: self._default_sale_price_currency_id(),
        help="Currency for the sales price. If empty, the company currency is used.",
    )
    cost_price_currency_id = fields.Many2one(
        "res.currency",
        "Cost Price Currency",
        default=lambda self: self._default_cost_price_currency_id(),
        help="Currency for the cost. If empty, the company currency is used.",
    )
    sale_currency_name = fields.Char(
        string="Sales Price Currency Name",
        compute="_compute_sale_currency_name",
    )
    cost_currency_name = fields.Char(
        compute="_compute_cost_currency_name",
    )
    has_movements = fields.Boolean(
        compute="_compute_has_movements",
    )

    def _product_currency_param_currency(self, param_name):
        currency_id = self.env["ir.config_parameter"].sudo().get_param(param_name)
        try:
            return self.env["res.currency"].browse(int(currency_id)).exists()
        except (TypeError, ValueError):
            return self.env["res.currency"]

    def _product_currency_default_currency_id(self, param_name):
        currency = self._product_currency_param_currency(param_name)
        if not currency or currency == self.env.company.currency_id:
            return False
        return currency.id

    def _default_sale_price_currency_id(self):
        return self._product_currency_default_currency_id(
            "product_currency.default_sale_price_currency_id"
        )

    def _default_cost_price_currency_id(self):
        return self._product_currency_default_currency_id(
            "product_currency.default_cost_price_currency_id"
        )

    @api.depends("sale_price_currency_id", "company_id", "company_id.currency_id")
    def _compute_sale_currency_name(self):
        for template in self:
            currency = (
                template.sale_price_currency_id
                or template.company_id.currency_id
                or template.env.company.currency_id
            )
            template.sale_currency_name = currency.name or ""

    @api.depends("cost_price_currency_id", "company_id", "company_id.currency_id")
    @api.depends_context("company")
    def _compute_cost_currency_name(self):
        for template in self:
            currency = (
                template.cost_price_currency_id
                or template.company_id.currency_id
                or template.env.company.currency_id
            )
            template.cost_currency_name = currency.name or ""

    @api.depends("product_variant_ids")
    def _compute_has_movements(self):
        for template in self:
            template.has_movements = template._product_currency_has_movements()

    def _product_currency_has_movements(self):
        self.ensure_one()
        variants = self.product_variant_ids
        if not variants:
            return False
        if "stock.move" in self.env:
            move = self.env["stock.move"].search(
                [
                    ("product_id", "in", variants.ids),
                    ("state", "=", "done"),
                ],
                limit=1,
            )
            if move:
                return True
        if "stock.valuation.layer" in self.env:
            layer = self.env["stock.valuation.layer"].search(
                [("product_id", "in", variants.ids)],
                limit=1,
            )
            if layer:
                return True
        return False

    def _product_currency_check_movements(self, vals):
        if "cost_price_currency_id" not in vals:
            return
        for rec in self:
            if vals["cost_price_currency_id"] == rec.cost_price_currency_id.id:
                continue
            if rec._product_currency_has_movements():
                raise UserError(
                    self.env._(
                        "You cannot change the cost currency of a product "
                        "that has stock movements."
                    )
                )

    @api.depends("sale_price_currency_id", "company_id", "company_id.currency_id")
    def _compute_currency_id(self):
        sale_products = self.filtered("sale_price_currency_id")
        for rec in sale_products:
            rec.currency_id = rec.sale_price_currency_id
        return super(ProductTemplate, self - sale_products)._compute_currency_id()

    @api.depends(
        "cost_price_currency_id",
        "company_id",
        "company_id.currency_id",
    )
    @api.depends_context("company")
    def _compute_cost_currency_id(self):
        cost_products = self.filtered("cost_price_currency_id")
        for rec in cost_products:
            rec.cost_currency_id = rec.cost_price_currency_id
        return super(ProductTemplate, self - cost_products)._compute_cost_currency_id()

    def write(self, vals):
        self._product_currency_check_movements(vals)
        return super().write(vals)
