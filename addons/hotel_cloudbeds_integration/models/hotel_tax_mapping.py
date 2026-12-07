
from odoo import fields, models


class HotelTaxMapping(models.Model):
    _name = "hotel.tax.mapping"
    _description = "Hotel Cloudbeds Tax Mapping"
    _order = "cloudbeds_tax_name"
    _rec_name = "cloudbeds_tax_name"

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

    cloudbeds_tax_id = fields.Char(
        string="Cloudbeds Tax ID",
        required=True,
        index=True,
    )

    cloudbeds_tax_name = fields.Char(
        string="Cloudbeds Tax Name",
        required=True,
    )

    cloudbeds_code = fields.Char(string="Cloudbeds Code")

    amount = fields.Float(
        string="Cloudbeds Rate",
        digits=(16, 5),
    )

    amount_type = fields.Char(string="Amount Type")

    inclusive_or_exclusive = fields.Char(
        string="Price Inclusion",
    )

    cloudbeds_kind = fields.Char(string="Cloudbeds Tax Kind")

    tax_id = fields.Many2one(
        "account.tax",
        string="Odoo Tax",
        check_company=True,
        domain="[('company_id', '=', company_id), "
               "('type_tax_use', '=', 'sale')]",
    )

    mapping_status = fields.Selection(
        [
            ("pending", "Pending"),
            ("mapped", "Mapped"),
        ],
        default="pending",
        string="Mapping Status",
    )

    raw_data = fields.Text(
        string="Original Cloudbeds Data",
        readonly=True,
    )

    active = fields.Boolean(default=True)

    _sql_constraints = [
        (
            "hotel_cloudbeds_tax_unique",
            "unique(hotel_id, cloudbeds_tax_id)",
            "This Cloudbeds tax already exists for this hotel.",
        ),
    ]

    def action_mark_mapped(self):
        for record in self:
            record.mapping_status = (
                "mapped" if record.tax_id else "pending"
            )
