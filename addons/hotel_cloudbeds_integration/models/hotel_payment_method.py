from odoo import fields, models


class HotelPaymentMethod(models.Model):
    _name = "hotel.payment.method"
    _description = "Hotel Payment Method"
    _order = "name"

    name = fields.Char(string="Payment Method", required=True)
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
    cloudbeds_method = fields.Char(string="Cloudbeds Method")
    card_types_json = fields.Text(string="Card Types")
    raw_data = fields.Text(string="Original Data", readonly=True)
    active = fields.Boolean(default=True)

    _sql_constraints = [
        (
            "hotel_cloudbeds_code_unique",
            "unique(hotel_id, cloudbeds_code)",
            "The Cloudbeds payment method code must be unique per hotel.",
        ),
    ]
