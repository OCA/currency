# Part of Odoo. See LICENSE file for full copyright and licensing details.

COMPANY_CURRENCY_LABEL_FIELDS = (
    "price_unit_company_currency",
    "price_subtotal_currency",
    "price_total_currency",
)


def apply_company_currency_labels(env, result):
    """Append the company currency symbol to the company-currency labels."""
    fields = (
        (result.get("models") or {})
        .get("account.move.line", {})
        .get("fields", {})
    )
    symbol = env.company.currency_id.symbol
    if not fields or not symbol:
        return result
    for field_name in COMPANY_CURRENCY_LABEL_FIELDS:
        field = fields.get(field_name)
        if not field:
            continue
        label = field.get("string")
        if not label or f"({symbol})" in label:
            continue
        field["string"] = f"{label} ({symbol})"
    return result
