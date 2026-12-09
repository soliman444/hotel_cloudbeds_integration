from odoo import api, fields, models, _
from odoo.exceptions import UserError


class HotelReservationAccounting(models.Model):
    _inherit = "hotel.reservation"

    accounting_status = fields.Selection(
        [
            ("pending", "Pending"),
            ("draft", "Draft Entry Created"),
            ("posted", "Posted"),
            ("reversed", "Reversed"),
        ],
        string="Accounting Status",
        default="pending",
        readonly=True,
        copy=False,
        index=True,
    )

    accounting_move_id = fields.Many2one(
        "account.move",
        string="Accounting Journal Entry",
        readonly=True,
        copy=False,
        ondelete="restrict",
        check_company=True,
    )

    accounting_date = fields.Date(
        string="Accounting Date",
        readonly=True,
        copy=False,
    )

    accounting_partner_id = fields.Many2one(
        "res.partner",
        string="Accounting Customer",
        readonly=True,
        copy=False,
    )

    accounting_amount = fields.Monetary(
        string="Recognized Reservation Amount",
        currency_field="hotel_currency_id",
        readonly=True,
        copy=False,
    )

    hotel_currency_id = fields.Many2one(
        related="hotel_id.currency_id",
        string="Hotel Currency",
    )

    accounting_collect_type = fields.Selection(
        [
            ("hotel", "Hotel Collect"),
            ("channel", "Channel Collect"),
        ],
        string="Collection Responsibility",
        readonly=True,
        copy=False,
    )
    accounting_move_history_ids = fields.Many2many(
        "account.move",
        "hotel_reservation_accounting_history_rel",
        "reservation_id",
        "move_id",
        string="Previous Accounting Entries",
        readonly=True,
        copy=False,
    )

    def _get_accounting_channel(self):
        self.ensure_one()

        channels = self.env["hotel.booking.channel"].search([
            ("hotel_id", "=", self.hotel_id.id),
            ("cloudbeds_source_id", "=", self.source_id),
            ("active", "=", True),
        ], limit=2)

        if len(channels) != 1:
            raise UserError(
                _("The booking source mapping is missing or ambiguous.")
            )

        return channels

    def _get_accounting_partner_and_account(self):
        self.ensure_one()

        channel = self._get_accounting_channel()

        if channel.payment_collect == "channel":

            partner = channel.partner_id

            if not partner:
                raise UserError(
                    _("Configure the platform customer for %s.")
                    % channel.source_name
                )

            account = (
                channel.receivable_account_id
                or self.hotel_id.platform_receivable_account_id
                or partner.with_company(
                    self.company_id
                ).property_account_receivable_id
            )

            collect_type = "channel"

        elif channel.payment_collect == "hotel":

            partner_ref = (
                "CLOUDBEDS-GUEST-%s-%s"
                % (
                    self.hotel_id.id,
                    self.guest_cloudbeds_id,
                )
            )

            if not self.guest_cloudbeds_id:
                raise UserError(
                    _("Cloudbeds Guest ID is required for Hotel Collect.")
                )

            Partner = self.env["res.partner"].with_company(
                self.company_id
            )

            partner = Partner.search([
                ("ref", "=", partner_ref),
                ("company_id", "in", [False, self.company_id.id]),
            ], limit=1)

            if not partner:
                partner = Partner.create({
                    "name": self.guest_name or _("Cloudbeds Guest"),
                    "ref": partner_ref,
                    "company_id": self.company_id.id,
                    "customer_rank": 1,
                })

            account = (
                self.hotel_id.guest_receivable_account_id
                or partner.with_company(
                    self.company_id
                ).property_account_receivable_id
            )

            collect_type = "hotel"

        else:
            raise UserError(
                _("Collection responsibility is not configured for %s.")
                % channel.source_name
            )

        if not partner:
            raise UserError(_("Accounting customer is missing."))

        if (
            partner.company_id
            and partner.company_id != self.company_id
        ):
            raise UserError(
                _("The accounting customer belongs to another company.")
            )

        if (
            not account
            or account.company_id != self.company_id
            or account.deprecated
            or account.account_type != "asset_receivable"
            or not account.reconcile
        ):
            raise UserError(
                _("A valid reconcilable receivable account is required.")
            )

        return partner, account, collect_type

    def _get_room_revenue_lines(self):
        self.ensure_one()

        return self.reservation_line_ids.filtered(
            lambda line: line.line_type == "room"
        )

    def _validate_reservation_for_accounting(self):
        self.ensure_one()

        if self.accounting_move_id:
            raise UserError(
                _("An accounting entry already exists for this reservation.")
            )

        if self.accounting_status in ("draft", "posted"):
            raise UserError(
                _("This reservation has already been processed.")
            )

        if self.reservation_status not in (
            "checked_in",
            "in_house",
        ):
            raise UserError(
                _("Revenue can only be recognized after Check-in.")
            )

        if self.invoice_details_status != "imported":
            raise UserError(
                _("Import reservation invoice details first.")
            )

        if not self.reservation_line_ids:
            raise UserError(
                _("Reservation financial details are missing.")
            )

        if not self.gross_amount or self.gross_amount <= 0:
            raise UserError(
                _("The reservation gross amount must be positive.")
            )

        hotel = self.hotel_id

        if not hotel.currency_id:
            raise UserError(
                _("Configure the hotel's operating currency.")
            )

        if not hotel.room_revenue_account_id:
            raise UserError(
                _("Configure the Room Revenue Account.")
            )

        revenue_account = hotel.room_revenue_account_id

        if (
            revenue_account.company_id != self.company_id
            or revenue_account.deprecated
            or revenue_account.account_type not in (
                "income",
                "income_other",
            )
        ):
            raise UserError(
                _("The Room Revenue Account is invalid.")
            )

        journal = hotel.adjustment_journal_id

        if (
            not journal
            or journal.company_id != self.company_id
            or journal.type != "general"
            or not journal.active
        ):
            raise UserError(
                _("Configure a valid General Adjustment Journal.")
            )

        # This first accounting version recognizes room revenue only.
        # Do not silently post products, taxes, fees or adjustments
        # to the room revenue account.

        unsupported_types = self.reservation_line_ids.filtered(
            lambda line:
                line.line_type not in ("room", "payment")
                and abs(line.amount) > 0.00001
        )

        if unsupported_types:
            raise UserError(
                _(
                    "This reservation contains additional products, "
                    "taxes, fees or adjustments. Configure their "
                    "accounting treatment before generating the entry."
                )
            )

        room_lines = self._get_room_revenue_lines()

        if not room_lines:
            raise UserError(_("No room details were found."))

        if any(line.amount <= 0 for line in room_lines):
            raise UserError(
                _("Room amounts must be positive.")
            )

        room_total = sum(room_lines.mapped("amount"))

        if hotel.currency_id.compare_amounts(
            room_total,
            self.gross_amount,
        ) != 0:
            raise UserError(
                _(
                    "Room total does not match reservation gross amount. "
                    "Accounting entry was not created."
                )
            )

        return journal, revenue_account, room_total

    
    

        company_amount = company_currency.round(company_amount)

        if company_currency.is_zero(company_amount):
            raise UserError(
                _("The converted accounting amount is zero.")
            )

        move_lines = [
            fields.Command.create({
                "name": _("Reservation Receivable - %s")
                % self.reservation_id,

                "partner_id": partner.id,
                "account_id": receivable_account.id,

                "debit": company_amount,
                "credit": 0.0,

                "currency_id": hotel_currency.id,
                "amount_currency": amount,
            }),

            fields.Command.create({
                "name": _("Room Revenue - %s")
                % self.reservation_id,

                "account_id": revenue_account.id,

                "debit": 0.0,
                "credit": company_amount,

                "currency_id": hotel_currency.id,
                "amount_currency": -amount,

                "analytic_distribution": (
                    {
                        self.hotel_id.analytic_account_id.id: 100.0
                    }
                    if self.hotel_id.analytic_account_id
                    else False
                ),
            }),
        ]

        
    def action_prepare_accounting_entry(self):
        self.ensure_one()

        if not self.env.user.has_group(
            "hotel_cloudbeds_integration.group_hotel_manager"
        ):
            raise UserError(
                _("Only hotel managers can prepare accounting entries.")
            )

        self.check_access_rights("write")
        self.check_access_rule("write")

        if self.accounting_move_id:
            if self.accounting_move_id.state != "cancel":
                raise UserError(
                    _("An active accounting entry already exists.")
                )

        journal, revenue_account, amount = (
            self._validate_reservation_for_accounting()
        )

        partner, receivable_account, collect_type = (
            self._get_accounting_partner_and_account()
        )

        accounting_date = (
            self.check_in_date
            or self.env.context.get("force_accounting_date")
            or fields.Date.context_today(self)
        )

        company = self.company_id
        hotel_currency = self.hotel_id.currency_id
        company_currency = company.currency_id

        if not company_currency or not hotel_currency:
            raise UserError(
                _("Company and hotel currencies must be configured.")
            )

        if not hotel_currency.active or not company_currency.active:
            raise UserError(
                _("Both currencies must be active.")
            )

        if hotel_currency != company_currency:
            if not hotel_currency.active:
                raise UserError(
                    _("Hotel currency is not active.")
                )

        # Determine the amount already collected by the OTA.
        # This is an OTA receivable, NOT a bank receipt.

        if collect_type == "channel":

            ota_collected = hotel_currency.round(
                self.guest_paid_to_ota_amount
            )

            if ota_collected < 0 or hotel_currency.compare_amounts(
                ota_collected, amount
            ) > 0:
                raise UserError(
                    _("OTA collected amount is outside the reservation total.")
                )

            unresolved = hotel_currency.round(
                amount - ota_collected
            )

            unallocated_account = (
                self.hotel_id.unallocated_collection_account_id
            )

            if unresolved and not unallocated_account:
                raise UserError(
                    _(
                        "Configure Unallocated Collection Receivable "
                        "in the hotel accounting settings."
                    )
                )

            if unresolved and (
                unallocated_account.company_id != company
                or unallocated_account.deprecated
                or unallocated_account.account_type != "asset_current"
                or not unallocated_account.reconcile
            ):
                raise UserError(
                    _("The unallocated collection account is invalid.")
                )

        else:
            # Hotel Collect: the guest is responsible for the full
            # reservation amount. OTA settlement splitting is not used.
            ota_collected = 0.0
            unresolved = 0.0
            unallocated_account = False

        # Convert the full revenue amount once.
        company_total = hotel_currency._convert(
            amount,
            company_currency,
            company,
            accounting_date,
        )

        company_total = company_currency.round(company_total)

        if company_currency.is_zero(company_total):
            raise UserError(
                _("The converted accounting amount is zero.")
            )

        move_lines = []

        if collect_type == "channel":

            # Amount held by OTA: platform partner receivable.
            if not hotel_currency.is_zero(ota_collected):

                ota_company_amount = company_currency.round(
                    hotel_currency._convert(
                        ota_collected,
                        company_currency,
                        company,
                        accounting_date,
                    )
                )

                move_lines.append(
                    fields.Command.create({
                        "name": _(
                            "OTA Collected - Reservation %s"
                        ) % self.reservation_id,
                        "partner_id": partner.id,
                        "account_id": receivable_account.id,
                        "debit": ota_company_amount,
                        "credit": 0.0,
                        "currency_id": hotel_currency.id,
                        "amount_currency": ota_collected,
                    })
                )

            # Unresolved amount: temporary asset account,
            # deliberately without guest or platform partner.
            if not hotel_currency.is_zero(unresolved):

                unresolved_company_amount = (
                    company_total - (
                        ota_company_amount
                        if not hotel_currency.is_zero(ota_collected)
                        else 0.0
                    )
                )

                move_lines.append(
                    fields.Command.create({
                        "name": _(
                            "Unallocated Collection - Reservation %s"
                        ) % self.reservation_id,
                        "account_id": unallocated_account.id,
                        "debit": unresolved_company_amount,
                        "credit": 0.0,
                        "currency_id": hotel_currency.id,
                        "amount_currency": unresolved,
                    })
                )

        else:
            # Hotel Collect: full amount is receivable from the guest.
            move_lines.append(
                fields.Command.create({
                    "name": _(
                        "Guest Receivable - Reservation %s"
                    ) % self.reservation_id,
                    "partner_id": partner.id,
                    "account_id": receivable_account.id,
                    "debit": company_total,
                    "credit": 0.0,
                    "currency_id": hotel_currency.id,
                    "amount_currency": amount,
                })
            )

        # Full room revenue is recognized exactly once.
        move_lines.append(
            fields.Command.create({
                "name": _(
                    "Room Revenue - Reservation %s"
                ) % self.reservation_id,
                "account_id": revenue_account.id,
                "debit": 0.0,
                "credit": company_total,
                "currency_id": hotel_currency.id,
                "amount_currency": -amount,
                "analytic_distribution": (
                    {
                        self.hotel_id.analytic_account_id.id: 100.0
                    }
                    if self.hotel_id.analytic_account_id
                    else False
                ),
            })
        )

        move = self.env["account.move"].with_company(
            company
        ).create({
            "move_type": "entry",
            "company_id": company.id,
            "journal_id": journal.id,
            "date": accounting_date,
            "ref": (
                "Cloudbeds Reservation %s"
                % self.reservation_id
            ),
            "narration": _(
                "Room revenue recognition at Check-in. "
                "Reservation: %s"
            ) % self.reservation_id,
            "line_ids": move_lines,
        })

        self.write({
            "accounting_move_id": move.id,
            "accounting_status": "draft",
            "accounting_date": accounting_date,
            "accounting_partner_id": partner.id,
            "accounting_amount": amount,
            "accounting_collect_type": collect_type,
        })

        return {
            "type": "ir.actions.act_window",
            "name": _("Draft Accounting Entry"),
            "res_model": "account.move",
            "view_mode": "form",
            "res_id": move.id,
            "target": "current",
        }

    def action_view_accounting_entry(self):
        self.ensure_one()

        if not self.accounting_move_id:
            raise UserError(
                _("No accounting entry exists for this reservation.")
            )

        return {
            "type": "ir.actions.act_window",
            "name": _("Accounting Journal Entry"),
            "res_model": "account.move",
            "view_mode": "form",
            "res_id": self.accounting_move_id.id,
            "target": "current",
        }

    def action_refresh_accounting_status(self):
        for record in self:
            move = record.accounting_move_id

            if not move:
                record.accounting_status = "pending"

            elif move.state == "posted":
                record.accounting_status = "posted"

            elif move.state == "draft":
                record.accounting_status = "draft"

            elif move.state == "cancel":
                record.accounting_status = "reversed"
    
    def action_reset_draft_accounting(self):
        self.ensure_one()

        if not self.env.user.has_group(
            "hotel_cloudbeds_integration.group_hotel_manager"
        ):
            raise UserError(
                _("Only hotel managers can reset accounting entries.")
            )

        move = self.accounting_move_id

        if not move:
            raise UserError(
                _("No accounting entry exists.")
            )

        if move.state != "cancel":
            raise UserError(
                _(
                    "Only cancelled entries can be detached. "
                    "Draft or posted entries must not be deleted."
                )
            )

        if move.company_id != self.company_id:
            raise UserError(
                _("The accounting entry belongs to another company.")
            )

        self.write({
            "accounting_move_history_ids": [
                fields.Command.link(move.id)
            ],
            "accounting_move_id": False,
            "accounting_status": "pending",
            "accounting_date": False,
            "accounting_partner_id": False,
            "accounting_amount": 0.0,
            "accounting_collect_type": False,
        })

        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Accounting Reset"),
                "message": _(
                    "Cancelled entry preserved in accounting history. "
                    "A replacement entry can now be prepared."
                ),
                "type": "success",
                "sticky": False,
            },
        }

    def action_refresh_accounting_status(self):
        for record in self:
                move = record.accounting_move_id

                if not move:
                    record.accounting_status = "pending"

                elif move.state == "posted":
                    record.accounting_status = "posted"

                elif move.state == "draft":
                    record.accounting_status = "draft"

                elif move.state == "cancel":
                    record.accounting_status = "reversed"        