
from odoo import fields, models


class HotelItemCategoryMapping(models.Model):
    _name = "hotel.item.category.mapping"
    _description = "Hotel Item Category Mapping"
    _order = "cloudbeds_category_name"
    _rec_name = "cloudbeds_category_name"

    hotel_id = fields.Many2one(
        "hotel.property",
        required=True,
        ondelete="cascade",
        index=True,
    )

    cloudbeds_category_id = fields.Char(
        required=True,
        index=True,
    )
    company_id = fields.Many2one(
        related="hotel_id.company_id",
        store=True,
        readonly=True,
    )

    cloudbeds_category_name = fields.Char(required=True)
    category_code = fields.Char()
    category_color = fields.Char()

    odoo_category_id = fields.Many2one(
        "product.category",
        string="Odoo Product Category",
    )

    raw_data = fields.Text(readonly=True)
    active = fields.Boolean(default=True)

    mapping_status = fields.Selection(
        [
            ("pending", "Pending"),
            ("mapped", "Mapped"),
        ],
        default="pending",
    )

    _sql_constraints = [
        (
            "hotel_category_unique",
            "unique(hotel_id, cloudbeds_category_id)",
            "Category already exists for this hotel.",
        ),
    ]

    def action_mark_mapped(self):
        for record in self:
            record.mapping_status = (
                "mapped" if record.odoo_category_id else "pending"
            )
