
import json
from datetime import timedelta
from decimal import Decimal, InvalidOperation

import requests

from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError


class HotelRevenue(models.Model):
    _name = "hotel.revenue"
    _description = "Hotel Daily Revenue"
    _order = "report_date desc, hotel_id"
    _check_company_auto = True

    name = fields.Char(
        compute="_compute_name",
        store=True,
    )

    hotel_id = fields.Many2one(
        "hotel.property",
        required=True,
        ondelete="restrict",
        index=True,
    )

    company_id = fields.Many2one(
        related="hotel_id.company_id",
        store=True,
        readonly=True,
    )

    currency_id = fields.Many2one(
        related="hotel_id.currency_id",
        readonly=True,
    )

    report_date = fields.Date(
        string="Service Date",
        required=True,
        default=lambda self: (
            fields.Date.context_today(self) - timedelta(days=1)
        ),
        index=True,
    )

    state = fields.Selection(
        [
            ("draft", "Draft"),
            ("synced", "Synchronized"),
            ("reviewed", "Reviewed"),
        ],
        default="draft",
        required=True,
        readonly=True,
        copy=False,
    )

    line_ids = fields.One2many(
        "hotel.revenue.line",
        "revenue_id",
        string="Revenue Details",
        readonly=True,
    )

    room_revenue = fields.Monetary(
        compute="_compute_totals",
        store=True,
    )

    items_revenue = fields.Monetary(
        compute="_compute_totals",
        store=True,
    )

    addon_revenue = fields.Monetary(
        compute="_compute_totals",
        store=True,
    )

    adjustments_total = fields.Monetary(
        compute="_compute_totals",
        store=True,
    )

    taxes_total = fields.Monetary(
        compute="_compute_totals",
        store=True,
    )

    fees_total = fields.Monetary(
        compute="_compute_totals",
        store=True,
    )

    cancellation_revenue = fields.Monetary(
        compute="_compute_totals",
        store=True,
    )

    payments_total = fields.Monetary(
        compute="_compute_totals",
        store=True,
    )

    refunds_total = fields.Monetary(
        compute="_compute_totals",
        store=True,
    )

    disputes_total = fields.Monetary(
        compute="_compute_totals",
        store=True,
    )

    other_total = fields.Monetary(
        compute="_compute_totals",
        store=True,
    )

    revenue_total = fields.Monetary(
        compute="_compute_totals",
        store=True,
    )

    net_movement = fields.Monetary(
        string="Revenue + Payments",
        compute="_compute_totals",
        store=True,
    )

    cloudbeds_total = fields.Monetary(
        string="Cloudbeds Report Total",
        readonly=True,
    )

    difference = fields.Monetary(
        compute="_compute_totals",
        store=True,
    )

    last_sync_at = fields.Datetime(
        readonly=True,
        copy=False,
    )

    aggregated_count = fields.Integer(
        string="Source Aggregated Count",
        readonly=True,
    )

    raw_response = fields.Text(
        string="Original Cloudbeds Response",
        readonly=True,
        copy=False,
    )

    _sql_constraints = [
        (
            "hotel_report_date_unique",
            "unique(hotel_id, report_date)",
            "A revenue report already exists for this hotel and date.",
        ),
    ]

    @api.depends("hotel_id.name", "report_date")
    def _compute_name(self):
        for record in self:
            record.name = "%s - %s" % (
                record.hotel_id.name or "",
                record.report_date or "",
            )

    @api.depends(
        "line_ids.amount",
        "line_ids.category",
        "cloudbeds_total",
    )
    def _compute_totals(self):
        for record in self:
            totals = {
                "room": 0.0,
                "items": 0.0,
                "addon": 0.0,
                "adjustment": 0.0,
                "tax": 0.0,
                "fee": 0.0,
                "cancellation": 0.0,
                "payment": 0.0,
                "refund": 0.0,
                "dispute": 0.0,
                "other": 0.0,
            }

            for line in record.line_ids:
                totals[line.category] += line.amount

            record.room_revenue = totals["room"]
            record.items_revenue = totals["items"]
            record.addon_revenue = totals["addon"]
            record.adjustments_total = totals["adjustment"]
            record.taxes_total = totals["tax"]
            record.fees_total = totals["fee"]
            record.cancellation_revenue = totals["cancellation"]
            record.payments_total = totals["payment"]
            record.refunds_total = totals["refund"]
            record.disputes_total = totals["dispute"]
            record.other_total = totals["other"]

            record.revenue_total = (
                totals["room"]
                + totals["items"]
                + totals["addon"]
                + totals["adjustment"]
                + totals["cancellation"]
            )

            record.net_movement = sum(totals.values())

            record.difference = (
                record.net_movement - record.cloudbeds_total
            )

    @api.model
    def _classify_transaction(self, transaction_type):
        key = transaction_type.strip().lower()

        mapping = {
            "room rate": "room",
            "room revenue": "room",
            "items & services": "items",
            "add-on": "addon",
            "addon": "addon",
            "adjustment": "adjustment",
            "tax": "tax",
            "taxes": "tax",
            "fee": "fee",
            "fees": "fee",
            "cancellation fee": "cancellation",
            "payment": "payment",
            "refund": "refund",
            "dispute": "dispute",
        }

        return mapping.get(key, "other")

    @api.model
    def _read_amount(self, value):
        if value == "-":
            return Decimal("0")

        if value is None or isinstance(value, bool):
            raise UserError(
                _("Missing or invalid Cloudbeds amount.")
            )

        try:
            amount = Decimal(str(value))
        except (InvalidOperation, ValueError, TypeError):
            raise UserError(
                _("Invalid Cloudbeds amount: %s") % value
            )

        if not amount.is_finite():
            raise UserError(_("Invalid numeric amount."))

        return amount

    def _get_connection(self):
        self.ensure_one()

        if self.company_id not in self.env.companies:
            raise UserError(
                _("The hotel company is not currently allowed.")
            )

        connection = self.hotel_id.cloudbeds_connection_ids.filtered(
            lambda rec: rec.active
        )

        if len(connection) != 1:
            raise UserError(
                _("Exactly one active Cloudbeds connection is required.")
            )

        if connection.state != "connected":
            raise UserError(
                _("Test the Cloudbeds connection first.")
            )

        if not connection.property_id:
            raise UserError(
                _("Cloudbeds Property ID is required.")
            )

        return connection

    def _insights_request(self, connection, query_body=None):
        self.ensure_one()

        base_url = (
            "https://api.cloudbeds.com/datainsights/v1.1"
        )

        headers = {
            "x-api-key": connection._get_api_key(),
            "X-PROPERTY-ID": str(connection.property_id),
            "Accept": "application/json",
        }

        try:
            if query_body is None:
                response = requests.get(
                    base_url + "/stock_reports/74",
                    headers=headers,
                    timeout=(10, 60),
                    allow_redirects=False,
                )
            else:
                # This POST executes a read-only report query.
                # It does not modify the saved report.
                response = requests.post(
                    base_url + "/stock_reports/74/query/data",
                    headers=headers,
                    params={
                        "mode": "Run",
                        "format": "raw",
                    },
                    json=query_body,
                    timeout=(10, 120),
                    allow_redirects=False,
                )
        except requests.exceptions.RequestException as exc:
            raise UserError(
                _("Could not connect to Cloudbeds Insights.")
            ) from exc

        if not 200 <= response.status_code < 300:
            raise UserError(
                _("Cloudbeds Insights returned HTTP %s.")
                % response.status_code
            )

        try:
            payload = response.json()
        except ValueError as exc:
            raise UserError(
                _("Cloudbeds returned invalid JSON.")
            ) from exc

        if not isinstance(payload, dict) or payload.get("error"):
            raise UserError(
                _("Invalid Cloudbeds report response.")
            )

        return payload

    def _build_report_query(self, config, connection):
        self.ensure_one()

        target_date = fields.Date.to_date(self.report_date)

        if str(config.get("id")) != "74":
            raise UserError(_("Unexpected Cloudbeds report ID."))

        if config.get("dataset_id") != 1:
            raise UserError(_("Unexpected report dataset."))

        original_filters = config.get("filters", {}).get("and")

        if not isinstance(original_filters, list):
            raise UserError(
                _("Unexpected Cloudbeds report filters.")
            )

        filters = [
            rule for rule in original_filters
            if rule.get("cdf", {}).get("column") != "service_date"
        ]

        filters += [
            {
                "cdf": {
                    "type": "default",
                    "column": "service_date",
                },
                "operator": "greater_than",
                "value": (
                    target_date - timedelta(days=1)
                ).isoformat(),
            },
            {
                "cdf": {
                    "type": "default",
                    "column": "service_date",
                },
                "operator": "less_than",
                "value": (
                    target_date + timedelta(days=1)
                ).isoformat(),
            },
        ]

        custom_cdfs = []

        for cdf in config.get("custom_cdfs") or []:
            custom_cdfs.append({
                key: cdf.get(key)
                for key in (
                    "name",
                    "description",
                    "formula",
                    "kind",
                    "format",
                )
            })

        # Reuse the tested historical-day query design.
        # YTD is only a container for the selected day's data
        # because the service_date filters restrict the result.
        today = fields.Date.context_today(self)

        if target_date.year != today.year or target_date >= today:
            raise UserError(
                _("This version supports past dates in the current year.")
            )

        return {
            "property_ids": [int(connection.property_id)],
            "columns": config["columns"],
            "group_rows": config["group_rows"],
            "group_columns": config.get("group_columns"),
            "filters": {"and": filters},
            "sort": config.get("sort"),
            "settings": config.get("settings"),
            "periods": config.get("periods"),
            "custom_cdfs": custom_cdfs,
            "formats": config.get("formats"),
            "comparisons": config.get("comparisons"),
        }

    def _parse_report(self, payload):
        self.ensure_one()

        if payload.get("type") != "PeriodSummary":
            raise UserError(
                _("Unexpected Cloudbeds report type.")
            )

        if payload.get("group_rows") != [
            "transaction_type",
            "custom_revenue_type",
        ]:
            raise UserError(
                _("Cloudbeds report grouping has changed.")
            )

        records = payload.get("records")

        if not isinstance(records, dict):
            raise UserError(
                _("Cloudbeds report records are missing.")
            )

        if "YTD" not in (payload.get("periods") or []):
            raise UserError(_("Report period is missing."))

        commands = []
        calculated_total = Decimal("0")

        for transaction_type, entries in records.items():
            if not isinstance(entries, dict):
                raise UserError(_("Invalid report structure."))

            for raw_name, values in entries.items():
                try:
                    raw_amount = values["YTD"][
                        "balance_due_amount"
                    ]["sum"]
                except (KeyError, TypeError):
                    raise UserError(
                        _("Missing financial value in report.")
                    )

                amount = self._read_amount(raw_amount)

                if raw_amount == "-":
                    continue

                calculated_total += amount

                commands.append(
                    fields.Command.create({
                        "transaction_type": transaction_type,
                        "source_name": raw_name.strip(),
                        "source_key": raw_name,
                        "category": self._classify_transaction(
                            transaction_type
                        ),
                        "amount": float(amount),
                    })
                )

        try:
            raw_total = payload["totals"]["YTD"][
                "balance_due_amount"
            ]["sum"]
        except (KeyError, TypeError):
            raise UserError(
                _("Cloudbeds report total is missing.")
            )

        cloudbeds_total = self._read_amount(raw_total)

        if self.currency_id.compare_amounts(
            float(calculated_total),
            float(cloudbeds_total),
        ) != 0:
            raise UserError(
                _("Report details do not match the Cloudbeds total.")
            )

        return commands, float(cloudbeds_total)

    def action_sync_revenue(self):
        self.ensure_one()

        if not self.env.user.has_group(
            "hotel_cloudbeds_integration.group_hotel_manager"
        ):
            raise UserError(
                _("Only hotel managers can synchronize reports.")
            )

        self.check_access_rights("write")
        self.check_access_rule("write")

        if self.state == "reviewed":
            raise UserError(
                _("Reset the report to draft before synchronizing.")
            )

        if not self.currency_id:
            raise UserError(
                _("Configure the hotel's operating currency first.")
            )

        connection = self._get_connection()

        config = self._insights_request(connection)

        body = self._build_report_query(
            config,
            connection,
        )

        payload = self._insights_request(
            connection,
            query_body=body,
        )

        commands, total = self._parse_report(payload)

        self.write({
            "line_ids": [
                fields.Command.clear(),
                *commands,
            ],
            "cloudbeds_total": total,
            "aggregated_count": (
                payload.get("aggregated_count") or 0
            ),
            "raw_response": json.dumps(
                payload,
                ensure_ascii=False,
                indent=2,
            ),
            "last_sync_at": fields.Datetime.now(),
            "state": "synced",
        })

        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Daily Revenue"),
                "message": _(
                    "Revenue report synchronized successfully."
                ),
                "type": "success",
                "sticky": False,
                "next": {
                    "type": "ir.actions.act_window_close",
                },
            },
        }

    def action_review(self):
        for record in self:
            if record.state != "synced":
                raise UserError(
                    _("Synchronize the report first.")
                )

            if not record.currency_id.is_zero(
                record.difference
            ):
                raise UserError(
                    _("The report totals do not match.")
                )

            if record.line_ids.filtered(
                lambda line: line.category == "other"
            ):
                raise UserError(
                    _("Review unclassified transaction types first.")
                )

            record.state = "reviewed"

    def action_reset_draft(self):
        self.write({"state": "draft"})

    @api.constrains("report_date")
    def _check_report_date(self):
        for record in self:
            if (
                record.report_date
                and record.report_date >
                fields.Date.context_today(record)
            ):
                raise ValidationError(
                    _("The report date cannot be in the future.")
                )


class HotelRevenueLine(models.Model):
    _name = "hotel.revenue.line"
    _description = "Hotel Daily Revenue Line"
    _order = "category, source_name"
    _rec_name = "source_name"

    revenue_id = fields.Many2one(
        "hotel.revenue",
        required=True,
        ondelete="cascade",
        index=True,
    )

    hotel_id = fields.Many2one(
        related="revenue_id.hotel_id",
        store=True,
    )

    company_id = fields.Many2one(
        related="revenue_id.company_id",
        store=True,
    )

    currency_id = fields.Many2one(
        related="revenue_id.currency_id",
    )

    report_date = fields.Date(
        related="revenue_id.report_date",
        store=True,
    )

    transaction_type = fields.Char(
        required=True,
    )

    source_name = fields.Char(
        required=True,
    )

    source_key = fields.Char()

    category = fields.Selection(
        [
            ("room", "Room Revenue"),
            ("items", "Items & Services"),
            ("addon", "Add-On"),
            ("adjustment", "Adjustment"),
            ("tax", "Tax"),
            ("fee", "Fee"),
            ("cancellation", "Cancellation Fee"),
            ("payment", "Payment"),
            ("refund", "Refund"),
            ("dispute", "Dispute"),
            ("other", "Unclassified"),
        ],
        required=True,
        index=True,
    )

    amount = fields.Monetary(
        required=True,
        currency_field="currency_id",
    )

# ======================================================
# Revenue Accounting Mapping
# ======================================================


class HotelRevenueAccounting(models.Model):
    _inherit = "hotel.revenue"

    mapped_line_count = fields.Integer(
        string="Mapped Lines",
        compute="_compute_mapping_status",
        store=True,
    )

    pending_line_count = fields.Integer(
        string="Pending Lines",
        compute="_compute_mapping_status",
        store=True,
    )

    accounting_mapping_status = fields.Selection(
        [
            ("pending", "Pending"),
            ("partial", "Partially Mapped"),
            ("mapped", "Mapped"),
        ],
        string="Accounting Mapping",
        compute="_compute_mapping_status",
        store=True,
    )

    last_mapping_at = fields.Datetime(
        string="Last Accounting Mapping",
        readonly=True,
        copy=False,
    )

    @api.depends("line_ids.mapping_status")
    def _compute_mapping_status(self):
        for record in self:

            mapped = record.line_ids.filtered(
                lambda line: line.mapping_status == "mapped"
            )

            pending = record.line_ids.filtered(
                lambda line: line.mapping_status != "mapped"
            )

            record.mapped_line_count = len(mapped)
            record.pending_line_count = len(pending)

            if not record.line_ids or not mapped:
                record.accounting_mapping_status = "pending"

            elif pending:
                record.accounting_mapping_status = "partial"

            else:
                record.accounting_mapping_status = "mapped"

    def action_sync_revenue(self):
        result = super().action_sync_revenue()

        self.write({
            "last_mapping_at": False,
        })

        return result

    def action_map_accounting(self):
        self.ensure_one()

        if not self.env.user.has_group(
            "hotel_cloudbeds_integration.group_hotel_manager"
        ):
            raise UserError(
                _("Only hotel managers can map accounting.")
            )

        self.check_access_rights("write")
        self.check_access_rule("write")

        if self.state not in ("synced", "reviewed"):
            raise UserError(
                _("Synchronize the revenue report first.")
            )

        if self.company_id not in self.env.companies:
            raise UserError(
                _("The hotel company is not allowed.")
            )

        if not self.line_ids:
            raise UserError(
                _("There are no revenue lines to map.")
            )

        for line in self.line_ids:
            line._resolve_accounting_mapping()

        self.last_mapping_at = fields.Datetime.now()

        pending = self.line_ids.filtered(
            lambda line: line.mapping_status != "mapped"
        )

        mapped_count = len(self.line_ids) - len(pending)

        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Accounting Mapping"),
                "message": _(
                    "Mapped Lines: %s\n"
                    "Pending Lines: %s"
                ) % (
                    mapped_count,
                    len(pending),
                ),
                "type": "warning" if pending else "success",
                "sticky": bool(pending),
                "next": {
                    "type": "ir.actions.act_window_close",
                },
            },
        }


class HotelRevenueLineAccounting(models.Model):
    _inherit = "hotel.revenue.line"

    _check_company_auto = True

    mapping_status = fields.Selection(
        [
            ("pending", "Pending"),
            ("mapped", "Mapped"),
        ],
        string="Mapping Status",
        default="pending",
        required=True,
        readonly=True,
        copy=False,
        index=True,
    )

    mapping_message = fields.Char(
        string="Mapping Result",
        readonly=True,
        copy=False,
    )

    account_id = fields.Many2one(
        "account.account",
        string="Mapped Account",
        check_company=True,
        readonly=True,
        copy=False,
    )

    journal_id = fields.Many2one(
        "account.journal",
        string="Mapped Journal",
        check_company=True,
        readonly=True,
        copy=False,
    )

    product_id = fields.Many2one(
        "product.product",
        string="Odoo Product",
        check_company=True,
        readonly=True,
        copy=False,
    )

    product_mapping_id = fields.Many2one(
        "hotel.product.mapping",
        string="Product Mapping",
        readonly=True,
        copy=False,
    )

    payment_method_id = fields.Many2one(
        "hotel.payment.method",
        string="Payment Method",
        readonly=True,
        copy=False,
    )

    tax_mapping_id = fields.Many2one(
        "hotel.tax.mapping",
        string="Tax Mapping",
        readonly=True,
        copy=False,
    )

    tax_ids = fields.Many2many(
        "account.tax",
        "hotel_revenue_line_tax_rel",
        "line_id",
        "tax_id",
        string="Mapped Taxes",
        readonly=True,
        copy=False,
        check_company=True,
    )

    analytic_account_id = fields.Many2one(
        "account.analytic.account",
        string="Analytic Account",
        check_company=True,
        readonly=True,
        copy=False,
    )

    # --------------------------------------------------
    # Mapping Helpers
    # --------------------------------------------------

    @api.model
    def _normalize_mapping_name(self, value):
        return " ".join(
            str(value or "").split()
        ).casefold()

    def _empty_mapping_values(self):
        self.ensure_one()

        return {
            "mapping_status": "pending",
            "mapping_message": False,
            "account_id": False,
            "journal_id": False,
            "product_id": False,
            "product_mapping_id": False,
            "payment_method_id": False,
            "tax_mapping_id": False,
            "tax_ids": [fields.Command.clear()],
            "analytic_account_id": False,
        }

    def _set_mapping_pending(self, message):
        self.ensure_one()

        values = self._empty_mapping_values()
        values["mapping_message"] = message

        self.write(values)

    def _set_mapping_success(self, values):
        self.ensure_one()

        result = self._empty_mapping_values()

        result.update(values)

        result.update({
            "mapping_status": "mapped",
            "mapping_message": _("Mapping completed."),
        })

        self.write(result)

    def _valid_account(self, account, income=False):
        self.ensure_one()

        if not account:
            return False

        if account.company_id != self.company_id:
            return False

        if account.deprecated:
            return False

        if income and account.account_type not in (
            "income",
            "income_other",
        ):
            return False

        return True

    # --------------------------------------------------
    # Room Revenue Mapping
    # --------------------------------------------------

    def _map_room_revenue(self):
        self.ensure_one()

        hotel = self.hotel_id

        account = hotel.room_revenue_account_id

        if not self._valid_account(account, income=True):
            return self._set_mapping_pending(
                _("Configure a valid Room Revenue Account.")
            )

        return self._set_mapping_success({
            "account_id": account.id,
            "analytic_account_id": (
                hotel.analytic_account_id.id or False
            ),
        })

    # --------------------------------------------------
    # Product and Service Mapping
    # --------------------------------------------------

    def _map_product_revenue(self):
        self.ensure_one()

        hotel = self.hotel_id

        Mapping = self.env[
            "hotel.product.mapping"
        ].with_company(self.company_id)

        source_name = self._normalize_mapping_name(
            self.source_name
        )

        mappings = Mapping.search([
            ("hotel_id", "=", hotel.id),
            ("active", "=", True),
        ])

        matches = mappings.filtered(
            lambda mapping:
                self._normalize_mapping_name(
                    mapping.cloudbeds_item_name
                ) == source_name
        )

        if not matches:
            return self._set_mapping_pending(
                _("No product mapping found for: %s")
                % self.source_name
            )

        if len(matches) > 1:
            return self._set_mapping_pending(
                _("Multiple product mappings found for: %s")
                % self.source_name
            )

        mapping = matches

        product = mapping.product_id.with_company(
            self.company_id
        )

        if not product:
            return self._set_mapping_pending(
                _("An Odoo product is not configured for: %s")
                % self.source_name
            )

        if (
            product.company_id
            and product.company_id != self.company_id
        ):
            return self._set_mapping_pending(
                _("The product belongs to another company.")
            )

        if not product.active:
            return self._set_mapping_pending(
                _("The mapped product is archived.")
            )

        # Account priority:
        # 1. Hotel product mapping override
        # 2. Odoo product income account
        # 3. Odoo product category income account

        account = (
            mapping.income_account_id
            or product.property_account_income_id
            or product.categ_id.property_account_income_categ_id
        )

        if not self._valid_account(account, income=True):
            return self._set_mapping_pending(
                _("No valid income account configured for: %s")
                % self.source_name
            )

        # Preserve explicitly configured taxes only.
        # Do not calculate or apply VAT during mapping.

        taxes = mapping.tax_ids

        invalid_taxes = taxes.filtered(
            lambda tax:
                tax.company_id != self.company_id
                or not tax.active
                or tax.type_tax_use != "sale"
        )

        if invalid_taxes:
            return self._set_mapping_pending(
                _("Invalid tax configuration for: %s")
                % self.source_name
            )

        return self._set_mapping_success({
            "account_id": account.id,
            "product_id": product.id,
            "product_mapping_id": mapping.id,
            "tax_ids": [
                fields.Command.set(taxes.ids)
            ],
            "analytic_account_id": (
                hotel.analytic_account_id.id or False
            ),
        })

    # --------------------------------------------------
    # Payment Mapping
    # --------------------------------------------------

    def _map_payment(self):
        self.ensure_one()

        hotel = self.hotel_id

        PaymentMethod = self.env[
            "hotel.payment.method"
        ]

        source_name = self._normalize_mapping_name(
            self.source_name
        )

        methods = PaymentMethod.search([
            ("hotel_id", "=", hotel.id),
            ("active", "=", True),
        ])

        matches = methods.filtered(
            lambda method:
                source_name in (
                    self._normalize_mapping_name(
                        method.name
                    ),
                    self._normalize_mapping_name(
                        method.cloudbeds_method
                    ),
                    self._normalize_mapping_name(
                        method.cloudbeds_code
                    ),
                )
        )

        if not matches:
            return self._set_mapping_pending(
                _("No payment method mapping found for: %s")
                % self.source_name
            )

        if len(matches) > 1:
            return self._set_mapping_pending(
                _("Multiple payment methods match: %s")
                % self.source_name
            )

        method = matches

        journal = method.journal_id

        if not journal:
            return self._set_mapping_pending(
                _("Configure a journal for: %s")
                % self.source_name
            )

        if (
            journal.company_id != self.company_id
            or journal.type not in ("bank", "cash")
            or not journal.active
        ):
            return self._set_mapping_pending(
                _("Invalid payment journal for: %s")
                % self.source_name
            )

        # Payments recorded in PMS are not necessarily
        # confirmed bank receipts.
        # Use the explicitly configured clearing account.

        account = method.payment_account_id

        # Cash payments may use the cash journal account
        # when no separate clearing account is configured.

        if not account and journal.type == "cash":
            account = journal.default_account_id

        if not self._valid_account(account):
            return self._set_mapping_pending(
                _("Configure a valid clearing account for: %s")
                % self.source_name
            )

        if account.account_type not in (
            "asset_current",
            "asset_receivable",
            "asset_cash",
        ):
            return self._set_mapping_pending(
                _("Invalid payment account type for: %s")
                % self.source_name
            )

        if journal.type == "bank" and not account.reconcile:
            return self._set_mapping_pending(
                _("The clearing account must allow reconciliation.")
            )

        if journal.type == "bank" and (
            account == journal.default_account_id
            or account.account_type == "asset_cash"
        ):
            return self._set_mapping_pending(
                _("Use a clearing account instead of a bank account.")
            )

        return self._set_mapping_success({
            "account_id": account.id,
            "journal_id": journal.id,
            "payment_method_id": method.id,
        })

    # --------------------------------------------------
    # Tax Mapping
    # --------------------------------------------------

    def _map_tax(self):
        self.ensure_one()

        source_name = self._normalize_mapping_name(
            self.source_name
        )

        mappings = self.env[
            "hotel.tax.mapping"
        ].search([
            ("hotel_id", "=", self.hotel_id.id),
            ("active", "=", True),
        ])

        matches = mappings.filtered(
            lambda mapping:
                source_name ==
                self._normalize_mapping_name(
                    mapping.cloudbeds_tax_name
                )
        )

        if len(matches) != 1:
            return self._set_mapping_pending(
                _("Tax mapping is missing or ambiguous: %s")
                % self.source_name
            )

        mapping = matches

        tax = mapping.tax_id

        if (
            not tax
            or tax.company_id != self.company_id
            or not tax.active
            or tax.type_tax_use != "sale"
        ):
            return self._set_mapping_pending(
                _("Configure a valid Odoo tax for: %s")
                % self.source_name
            )

        # Map the tax definition only.
        # Actual tax accounts will be determined
        # when accounting entries are generated.

        return self._set_mapping_success({
            "tax_mapping_id": mapping.id,
            "tax_ids": [
                fields.Command.set(tax.ids)
            ],
        })

    # --------------------------------------------------
    # Main Mapping Dispatcher
    # --------------------------------------------------

    def _resolve_accounting_mapping(self):
        self.ensure_one()

        if self.company_id not in self.env.companies:
            raise UserError(
                _("The hotel company is not allowed.")
            )

        if self.category == "room":
            return self._map_room_revenue()

        if self.category in ("items", "addon"):
            return self._map_product_revenue()

        if self.category == "payment":
            return self._map_payment()

        if self.category == "tax":
            return self._map_tax()

        # Do not guess accounting treatment for refunds,
        # disputes, adjustments or service fees.

        return self._set_mapping_pending(
            _("Accounting treatment requires review: %s")
            % self.transaction_type
        )
