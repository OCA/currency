# Part of Odoo. See LICENSE file for full copyright and licensing details.


def post_init_hook(env):
    precision = env["decimal.precision"].precision_get("Product Price")
    env.cr.execute(
        "UPDATE res_currency SET price_precision = %s "
        "WHERE price_precision IS NULL OR price_precision = 0",
        (precision,),
    )
