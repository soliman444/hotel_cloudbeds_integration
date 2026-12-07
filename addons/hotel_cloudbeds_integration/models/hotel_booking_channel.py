from odoo import fields, models


class HotelBookingChannel(models.Model):
    _name = "hotel.booking.channel"
    _description = "Hotel Booking Channel"
    _order = "source_name"
    _rec_name = "source_name"

    source_name = fields.Char(string="Source Name", required=True)
    hotel_id = fields.Many2one(
        "hotel.property",
        required=True,
        ondelete="cascade",
        index=True,
    )
    cloudbeds_source_id = fields.Char(
        string="Cloudbeds Source ID",
        required=True,
        index=True,
    )
    property_id = fields.Char(string="Cloudbeds Property ID")
    is_third_party = fields.Boolean(string="Third Party")
    payment_collect = fields.Selection(
        [
            ("hotel", "Hotel Collect"),
            ("channel", "Channel Collect"),
        ],
        string="Payment Collect",
    )
    commission = fields.Float(digits=(16, 5))
    taxes_json = fields.Text(string="Taxes")
    fees_json = fields.Text(string="Fees")
    raw_data = fields.Text(string="Original Data", readonly=True)
    active = fields.Boolean(default=True)

    _sql_constraints = [
        (
            "hotel_cloudbeds_source_unique",
            "unique(hotel_id, cloudbeds_source_id)",
            "The Cloudbeds source ID must be unique per hotel.",
        ),
    ]
