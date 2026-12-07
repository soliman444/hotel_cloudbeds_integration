
from odoo import fields, models


class HotelPaymentMethod(models.Model):
    _name = "hotel.payment.method"
    _description = "Hotel Payment Method"
    _order = "name"

    name = fields.Char(
        string="Payment Method",
        required=True,
    )

    hotel_id = fields.Many2one(
        "hotel.property",
        required=True,
        ondelete="cascade",
        index=True,
    )

    cloudbeds_code = fields.Char(
        string="Cloudbeds Code",
        required=True,
        index=True,
    )

    cloudbeds_method = fields.Char(
        string="Cloudbeds Method",
    )

    card_types_json = fields.Text(
        string="Card Types",
    )

    raw_data = fields.Text(
        string="Original Cloudbeds Data",
        readonly=True,
    )

    company_id = fields.Many2one(
        related="hotel_id.company_id",
        store=True,
        readonly=True,
    )

    journal_id = fields.Many2one(
        "account.journal",
        string="Odoo Journal",
        check_company=True,
        domain="[('company_id', '=', company_id), ('type', 'in', ['bank','cash'])]",
        help="Journal used to record receipts through this method.",
    )

    payment_account_id = fields.Many2one(
        "account.account",
        string="Outstanding / Clearing Account",
        check_company=True,
        domain="[('company_id', '=', company_id), ('reconcile', '=',True )]",
        help="Optional clearing account for this payment method.",
    )

    mapping_status = fields.Selection(
        [
            ("pending", "Pending"),
            ("mapped", "Mapped"),
        ],
        default="pending",
        string="Mapping Status",
        copy=False,
    )


    active = fields.Boolean(default=True)

    _sql_constraints = [
        (
            "hotel_cloudbeds_code_unique",
            "unique(hotel_id, cloudbeds_code)",
            "The Cloudbeds payment method code must be unique per hotel.",
        ),
    ]

    
    def action_mark_mapped(self):
        for record in self:
            record.mapping_status = (
                "mapped"
                if record.journal_id
                else "pending"
            )
