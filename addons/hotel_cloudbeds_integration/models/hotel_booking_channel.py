
from odoo import fields, models


class HotelBookingChannel(models.Model):
    _name = "hotel.booking.channel"
    _description = "Hotel Booking Channel"
    _order = "source_name"
    _rec_name = "source_name"

    source_name = fields.Char(
        string="Source Name",
        required=True,
    )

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

    property_id = fields.Char(
        string="Cloudbeds Property ID",
    )

    is_third_party = fields.Boolean(
        string="Third Party",
    )

    payment_collect = fields.Selection(
        [
            ("hotel", "Hotel Collect"),
            ("channel", "Channel Collect"),
        ],
        string="Payment Collect",
    )

    commission = fields.Float(
        string="Commission",
        digits=(16, 5),
    )

    # Odoo Accounting Mapping
    mapping_status = fields.Selection(
        [
            ("pending", "Pending"),
            ("mapped", "Mapped"),
        ],
        default="pending",
        string="Mapping Status",
    )

    taxes_json = fields.Text(string="Taxes")
    fees_json = fields.Text(string="Fees")

    raw_data = fields.Text(
        string="Original Cloudbeds Data",
        readonly=True,
    )

    company_id = fields.Many2one(
        related="hotel_id.company_id",
        store=True,
        readonly=True,
    )

    partner_id = fields.Many2one(
        "res.partner",
        string="Odoo Customer / Platform",
        check_company=True,
        domain="['|', ('company_id', '=', False), "
               "('company_id', '=', company_id)]",
        help="The customer or booking platform responsible "
             "for the reservation receivable.",
    )

    receivable_account_id = fields.Many2one(
        "account.account",
        string="Receivable Account Override",
        check_company=True,
        domain="[('company_id', '=', company_id), ('account_type', '=', 'asset_receivable'),('reconcile', '=', True)]",
        help="Optional override. If empty, use the receivable "
             "account configured on the Odoo customer.",
    )


    active = fields.Boolean(default=True)

    _sql_constraints = [
        (
            "hotel_cloudbeds_source_unique",
            "unique(hotel_id, cloudbeds_source_id)",
            "The Cloudbeds source ID must be unique per hotel.",
        ),
    ]

    def action_mark_mapped(self):
        for record in self:
            if record.payment_collect == "hotel":
                record.mapping_status = "mapped" if record.partner_id else "pending"
            elif record.payment_collect == "channel":
                record.mapping_status = (
                    "mapped"
                    if record.partner_id and record.receivable_account_id
                    else "pending"
                )
