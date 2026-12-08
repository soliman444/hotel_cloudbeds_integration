from odoo import fields, models


class CloudbedsImportSnapshot(models.Model):
    _name = "hotel.cloudbeds.import.snapshot"
    _description = "Cloudbeds Import Snapshot"
    _order = "imported_at desc, id desc"

    name = fields.Char(required=True)
    connection_id = fields.Many2one(
        "hotel.cloudbeds.connection",
        required=True,
        ondelete="cascade",
        index=True,
    )
    hotel_id = fields.Many2one(
        "hotel.property",
        related="connection_id.hotel_id",
        store=True,
        readonly=True,
    )
    dataset = fields.Selection(
        [
            ("hotel_details", "Hotel Details"),
            ("payment_methods", "Payment Methods"),
            ("booking_sources", "Booking Sources"),
            ("items", "Products and Services"),
            ("item_categories", "Item Categories"),
            ("taxes_fees", "Taxes and Fees"),
            ("reservations", "Reservations"),
        ],
        required=True,
        index=True,
    )
    state = fields.Selection(
        [
            ("success", "Success"),
            ("failed", "Failed"),
        ],
        required=True,
    )
    record_count = fields.Integer(default=0)
    imported_at = fields.Datetime(
        default=fields.Datetime.now,
        required=True,
    )
    raw_response = fields.Text(
        string="Raw API Response",
        readonly=True,
    )
    error_message = fields.Text(readonly=True)

    _sql_constraints = [
        (
            "connection_dataset_unique",
            "unique(connection_id, dataset)",
            "Each Cloudbeds dataset is stored once per connection and updated on the next import.",
        ),
    ]
