
import json

from odoo import fields, models


class HotelReservationLine(models.Model):
    _name = "hotel.reservation.line"
    _description = "Hotel Reservation Financial Detail"
    _order = "sequence, id"

    reservation_record_id = fields.Many2one(
        "hotel.reservation",
        required=True,
        ondelete="cascade",
        index=True,
    )

    company_id = fields.Many2one(
        related="reservation_record_id.company_id",
        store=True,
    )

    sequence = fields.Integer(default=10)

    line_type = fields.Selection(
        [
            ("room", "Room"),
            ("payment", "Payment"),
            ("adjustment", "Adjustment"),
            ("product", "Additional Product"),
            ("addon", "Add-On"),
            ("tax", "Tax"),
            ("fee", "Fee"),
        ],
        required=True,
        index=True,
    )

    name = fields.Char(required=True)

    cloudbeds_reference = fields.Char()

    room_name = fields.Char()
    room_type_name = fields.Char()

    date_from = fields.Date()
    date_to = fields.Date()

    nights = fields.Integer()

    payment_method = fields.Char()
    payment_datetime = fields.Datetime()

    amount = fields.Float(
        digits=(16, 5),
        required=True,
    )

    raw_data = fields.Text(readonly=True)

    @staticmethod
    def _dump_json(value):
        return json.dumps(
            value,
            ensure_ascii=False,
            indent=2,
        )
