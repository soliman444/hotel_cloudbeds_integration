
from odoo import fields, models


class HotelReservation(models.Model):
    _name = "hotel.reservation"
    _description = "Cloudbeds Hotel Reservation"
    _order = "check_in_date desc, id desc"
    _rec_name = "reservation_id"

    hotel_id = fields.Many2one(
        "hotel.property",
        string="Hotel",
        required=True,
        ondelete="restrict",
        index=True,
    )

    company_id = fields.Many2one(
        related="hotel_id.company_id",
        store=True,
        readonly=True,
    )

    connection_id = fields.Many2one(
        "hotel.cloudbeds.connection",
        required=True,
        ondelete="restrict",
        index=True,
    )

    reservation_id = fields.Char(
        string="Cloudbeds Reservation ID",
        required=True,
        index=True,
    )

    reservation_status = fields.Char(
        string="Cloudbeds Status",
        index=True,
    )

    guest_name = fields.Char(
        string="Guest Name",
    )

    guest_cloudbeds_id = fields.Char(
        string="Cloudbeds Guest ID",
    )

    source_id = fields.Char(
        string="Cloudbeds Source ID",
        index=True,
    )

    check_in_date = fields.Date(
        string="Check-in Date",
        index=True,
    )

    check_out_date = fields.Date(
        string="Check-out Date",
    )

    # Cloudbeds Financial Information

    cloudbeds_balance = fields.Float(
        string="Cloudbeds Balance",
        digits=(16, 5),
        readonly=True,
        help="Balance returned by Cloudbeds. "
             "This is not automatically treated as gross revenue "
             "or net settlement.",
    )

    gross_amount = fields.Float(
        string="Gross Reservation Amount",
        digits=(16, 5),
        readonly=True,
    )

    commission_amount = fields.Float(
        string="Actual Commission",
        digits=(16, 5),
        readonly=True,
    )

    tax_deductions_amount = fields.Float(
        string="Actual Tax Deductions",
        digits=(16, 5),
        readonly=True,
    )

    other_fees_amount = fields.Float(
        string="Actual Other Fees",
        digits=(16, 5),
        readonly=True,
    )

    other_deductions_amount = fields.Float(
        string="Actual Other Deductions",
        digits=(16, 5),
        readonly=True,
    )

    net_settlement_amount = fields.Float(
        string="Net Settlement Amount",
        digits=(16, 5),
        readonly=True,
        help="Actual net amount reported by the source. "
             "Never calculated using a fixed commission rate.",
    )

    actual_payout_amount = fields.Float(
        string="Actual Bank Payout",
        digits=(16, 5),
        readonly=True,
        help="Actual amount received in the bank. "
             "This must come from bank reconciliation or settlement data.",
    )

    financial_data_status = fields.Selection(
        [
            ("unknown", "Not Available"),
            ("partial", "Partially Available"),
            ("complete", "Complete"),
            ("verified", "Verified"),
        ],
        string="Financial Data Status",
        default="unknown",
        readonly=True,
    )

    financial_raw_data = fields.Text(
        string="Original Financial Data",
        readonly=True,
    )


    raw_data = fields.Text(
        string="Original Cloudbeds Reservation",
        readonly=True,
    )

    imported_at = fields.Datetime(
        string="Last Imported",
        default=fields.Datetime.now,
    )

    revenue_status = fields.Selection(
        [
            ("pending", "Pending"),
            ("recognized", "Recognized"),
            ("cancelled", "Cancelled"),
        ],
        string="Revenue Status",
        default="pending",
        index=True,
    )

    invoice_id = fields.Many2one(
        "account.move",
        string="Revenue Invoice",
        readonly=True,
        copy=False,
        ondelete="restrict",
    )

    _sql_constraints = [
        (
            "hotel_reservation_unique",
            "unique(hotel_id, reservation_id)",
            "This reservation already exists for this hotel.",
        ),
    ]
