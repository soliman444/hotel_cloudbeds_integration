import json

from odoo import api, fields, models, _
from odoo.exceptions import UserError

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

    # Reservation Invoice Details

    reservation_line_ids = fields.One2many(
        "hotel.reservation.line",
        "reservation_record_id",
        string="Reservation Details",
        readonly=True,
    )

    invoice_details_imported_at = fields.Datetime(
        string="Invoice Details Last Imported",
        readonly=True,
    )

    invoice_details_raw_data = fields.Text(
        string="Original Invoice Information",
        readonly=True,
    )

    invoice_details_status = fields.Selection(
        [
            ("pending", "Not Imported"),
            ("imported", "Imported"),
            ("partial", "Partially Imported"),
        ],
        default="pending",
        readonly=True,
        string="Invoice Details Status",
    )

    # OTA Settlement Tracking

    guest_paid_to_ota_amount = fields.Monetary(
        string="Guest Paid to OTA",
        currency_field="hotel_currency_id",
        compute="_compute_ota_settlement",
        store=True,
        readonly=True,
    )

    unresolved_collection_amount = fields.Monetary(
        string="Collection Responsibility Unresolved",
        currency_field="hotel_currency_id",
        compute="_compute_ota_settlement",
        store=True,
        readonly=True,
    )

    settlement_status = fields.Selection(
        [
            ("unresolved", "Unresolved"),
            ("awaiting_ota", "Awaiting OTA Settlement"),
            ("partial", "Partially Settled"),
            ("settled", "Settled"),
            ("review", "Requires Review"),
        ],
        string="Settlement Status",
        default="unresolved",
        copy=False,
    )

    settlement_notes = fields.Text(
        string="Settlement Notes",
    )

    @api.depends(
        "gross_amount",
        "reservation_line_ids.line_type",
        "reservation_line_ids.amount",
        "reservation_line_ids.payment_method",
        "source_id",
        "hotel_id",
    )
    def _compute_ota_settlement(self):
        for record in self:
            ota_amount = 0.0

            channel = self.env["hotel.booking.channel"].search([
                ("hotel_id", "=", record.hotel_id.id),
                ("cloudbeds_source_id", "=", record.source_id),
                ("active", "=", True),
            ], limit=1)

            if channel and channel.payment_collect == "channel":
                source_name = " ".join(
                    (channel.source_name or "").casefold().split()
                )

                for line in record.reservation_line_ids.filtered(
                    lambda item: item.line_type == "payment"
                ):
                    payment_name = " ".join(
                        (line.payment_method or "").casefold().split()
                    )

                    # Count only payments explicitly identified
                    # as collected by the mapped booking platform.
                    if (
                        payment_name
                        and (
                            payment_name == source_name
                            or payment_name in source_name
                            or source_name in payment_name
                        )
                        and line.amount > 0
                    ):
                        ota_amount += line.amount

            currency = record.hotel_id.currency_id

            if currency:
                ota_amount = currency.round(ota_amount)

            record.guest_paid_to_ota_amount = ota_amount

            unresolved = max(
                record.gross_amount - ota_amount,
                0.0,
            )

            if currency:
                unresolved = currency.round(unresolved)

            record.unresolved_collection_amount = unresolved


    @staticmethod
    def _cloudbeds_amount(value):
        try:
            return float(value or 0.0)
        except (ValueError, TypeError):
            return 0.0

    def action_import_invoice_details(self):
        self.ensure_one()

        if not self.env.user.has_group(
            "hotel_cloudbeds_integration.group_hotel_manager"
        ):
            raise UserError(
                _("Only hotel managers can import invoice details.")
            )

        self.check_access_rights("write")
        self.check_access_rule("write")

        connection = self.connection_id

        if connection.state != "connected":
            raise UserError(
                _("Test the Cloudbeds connection first.")
            )

        if not connection.property_id:
            raise UserError(
                _("Cloudbeds Property ID is required.")
            )

        # Do not replace details after an accounting invoice
        # has been created. This prevents changing its source data.
        if self.invoice_id:
            raise UserError(
                _("Invoice details cannot be replaced after accounting creation.")
            )

        payload, raw_response = connection._cloudbeds_get(
            "getReservationInvoiceInformation",
            {
                "propertyID": connection.property_id,
                "reservationID": self.reservation_id,
            },
        )

        data = payload.get("data")

        if not payload.get("success") or not isinstance(data, dict):
            raise UserError(
                _("Cloudbeds returned invalid reservation invoice data.")
            )

        commands = []
        sequence = 10

        def add_line(line_type, name, amount, raw,
                     reference=False, **extra):

            nonlocal sequence

            values = {
                "line_type": line_type,
                "name": str(name or line_type),
                "amount": self._cloudbeds_amount(amount),
                "cloudbeds_reference": str(reference or ""),
                "raw_data": json.dumps(
                    raw,
                    ensure_ascii=False,
                    indent=2,
                ),
                "sequence": sequence,
            }

            values.update(extra)

            commands.append(
                fields.Command.create(values)
            )

            sequence += 10

        # ---------------------------------------------
        # Rooms
        # ---------------------------------------------

        for room in data.get("reservationRooms") or []:

            add_line(
                "room",
                room.get("roomTypeName") or "Room",
                room.get("roomTotal"),
                room,
                reference=room.get("roomID"),
                room_name=room.get("roomName"),
                room_type_name=room.get("roomTypeName"),
                date_from=room.get("startDate") or False,
                date_to=room.get("endDate") or False,
                nights=int(room.get("nights") or 0),
            )

        # ---------------------------------------------
        # Payments
        # ---------------------------------------------

        for payment in data.get("reservationPayments") or []:

            add_line(
                "payment",
                payment.get("paymentType") or "Payment",
                payment.get("paymentAmount"),
                payment,
                reference=payment.get("paymentID"),
                payment_method=payment.get("paymentType"),
                payment_datetime=(
                    payment.get("paymentDateTimeUTC")
                    or payment.get("paymentDateTime")
                    or False
                ),
            )

        # ---------------------------------------------
        # Adjustments
        # ---------------------------------------------

        for item in data.get("reservationAdjustments") or []:

            add_line(
                "adjustment",
                item.get("description") or item.get("name") or "Adjustment",
                item.get("amount"),
                item,
                reference=item.get("adjustmentID"),
            )

        # ---------------------------------------------
        # Additional Products
        # ---------------------------------------------

        for item in data.get("reservationAdditionalProducts") or []:

            add_line(
                "product",
                item.get("name") or item.get("description") or "Product",
                item.get("amount") or item.get("total"),
                item,
                reference=item.get("itemID"),
            )

        # ---------------------------------------------
        # Add-ons
        # ---------------------------------------------

        for item in data.get("reservationAddOnProducts") or []:

            add_line(
                "addon",
                item.get("name") or item.get("description") or "Add-On",
                item.get("amount") or item.get("total"),
                item,
                reference=item.get("itemID"),
            )

        # ---------------------------------------------
        # Taxes
        # ---------------------------------------------

        for item in data.get("reservationTaxes") or []:

            add_line(
                "tax",
                item.get("name") or item.get("taxName") or "Tax",
                item.get("amount"),
                item,
                reference=item.get("taxID"),
            )

        # ---------------------------------------------
        # Fees
        # ---------------------------------------------

        for item in data.get("reservationFees") or []:

            add_line(
                "fee",
                item.get("name") or item.get("feeName") or "Fee",
                item.get("amount"),
                item,
                reference=item.get("feeID"),
            )

        balance = self._cloudbeds_amount(
            data.get("balance")
        )

        details = data.get("balanceDetailed") or {}

        gross = self._cloudbeds_amount(
            details.get("grandTotal")
            if details.get("grandTotal") is not None
            else data.get("reservationRoomsTotal")
        )

        paid = self._cloudbeds_amount(
            details.get("paid")
            if details.get("paid") is not None
            else data.get("reservationPaymentsTotal")
        )

        # Verify source totals before replacing old details.
        room_total = sum(
            self._cloudbeds_amount(
                item.get("roomTotal")
            )
            for item in data.get("reservationRooms") or []
        )

        source_room_total = self._cloudbeds_amount(
            data.get("reservationRoomsTotal")
        )

        if abs(room_total - source_room_total) > 0.01:
            raise UserError(
                _("Room details do not match Cloudbeds room total.")
            )

        self.write({
            "gross_amount": gross,
            "cloudbeds_balance": balance,
            "financial_raw_data": json.dumps(
                data,
                ensure_ascii=False,
                indent=2,
            ),
            "invoice_details_raw_data": json.dumps(
                payload,
                ensure_ascii=False,
                indent=2,
            ),
            "invoice_details_imported_at": fields.Datetime.now(),
            "invoice_details_status": "imported",
            "financial_data_status": "partial",
            "reservation_line_ids": [
                fields.Command.clear(),
                *commands,
            ],
        })

        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Reservation Details"),
                "message": _(
                    "Invoice details imported successfully.\n"
                    "Rooms: %s\n"
                    "Payments: %s\n"
                    "Gross: %s\n"
                    "Paid: %s\n"
                    "Balance: %s"
                ) % (
                    len(data.get("reservationRooms") or []),
                    len(data.get("reservationPayments") or []),
                    gross,
                    paid,
                    balance,
                ),
                "type": "success",
                "sticky": True,
            },
        }


    _sql_constraints = [
        (
            "hotel_reservation_unique",
            "unique(hotel_id, reservation_id)",
            "This reservation already exists for this hotel.",
        ),
    ]
