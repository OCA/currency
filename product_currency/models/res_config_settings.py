from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    product_currency_default_sale_price_currency_id = fields.Many2one(
        "res.currency",
        string="Default Sales Price Currency",
        config_parameter="product_currency.default_sale_price_currency_id",
        help="If empty, new products use the company currency for the sales price.",
    )
    product_currency_default_cost_price_currency_id = fields.Many2one(
        "res.currency",
        string="Default Cost Currency",
        config_parameter="product_currency.default_cost_price_currency_id",
        help="If empty, new products use the company currency for the cost.",
    )
