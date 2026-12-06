{
    "name": "Product Currency",
    "version": "19.0.1.0.0",
    "category": "Products",
    "sequence": 10,
    "summary": "Select sales and cost currencies on product templates",
    "author": "andyengit, Odoo Community Association (OCA)",
    "website": "https://github.com/OCA/currency",
    "license": "AGPL-3",
    "depends": [
        "product",
    ],
    "data": [
        "security/product_currency_security.xml",
        "views/res_config_settings_views.xml",
        "views/product_template_views.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "product_currency/static/src/scss/product_currency.scss",
        ],
    },
    "installable": True,
    "auto_install": False,
    "application": False,
}
