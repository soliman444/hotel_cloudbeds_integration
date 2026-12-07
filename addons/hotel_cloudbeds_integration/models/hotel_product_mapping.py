
from odoo import fields, models


class HotelProductMapping(models.Model):
    _name = "hotel.product.mapping"
    _description = "Hotel Product Mapping"
    _order = "cloudbeds_item_name"
    _rec_name = "cloudbeds_item_name"

    hotel_id = fields.Many2one(
        "hotel.property",
        required=True,
        ondelete="cascade",
        index=True,
    )
    company_id = fields.Many2one(
        related="hotel_id.company_id",
        store=True,
        readonly=True,
    )
    cloudbeds_item_id = fields.Char(
        required=True,
        index=True,
    )

    product_id = fields.Many2one(
        "product.product",
        string="Odoo Product",
        check_company=True,
    )

    income_account_id = fields.Many2one(
        "account.account",
        string="Income Account Override",
        check_company=True,
        domain="[('company_id', '=', company_id), ('account_type', 'in', ['income', 'income_other'])]",
        help="Optional hotel-specific income account. "
             "If empty, use the product income account, "
             "then the hotel's default revenue account.",
    )

    tax_ids = fields.Many2many(
        "account.tax",
        string="Odoo Sales Taxes",
        domain="[('company_id', '=', company_id), ('type_tax_use', '=', 'sale')]",
        help="Taxes to apply to this product when generating hotel invoices.",
    )


    cloudbeds_item_name = fields.Char(required=True)

    item_code = fields.Char()
    sku = fields.Char()

    item_type = fields.Selection(
        [
            ("product", "Product"),
            ("service", "Service"),
            ("mealplan", "Meal Plan"),
            ("other", "Other"),
        ],
    )

    cloudbeds_price = fields.Float(
        digits=(16, 5),
    )

    stock_inventory = fields.Boolean()

    category_mapping_id = fields.Many2one(
        "hotel.item.category.mapping",
        string="Cloudbeds Category",
        domain="[('hotel_id', '=', hotel_id)]",
    )

    raw_data = fields.Text(readonly=True)

    mapping_status = fields.Selection(
        [
            ("pending", "Pending"),
            ("mapped", "Mapped"),
        ],
        default="pending",
    )

    active = fields.Boolean(default=True)

    _sql_constraints = [
        (
            "hotel_item_unique",
            "unique(hotel_id, cloudbeds_item_id)",
            "Item already exists for this hotel.",
        ),
    ]

    def action_mark_mapped(self):
        for record in self:
            record.mapping_status = (
                "mapped" if record.product_id else "pending"
            )
