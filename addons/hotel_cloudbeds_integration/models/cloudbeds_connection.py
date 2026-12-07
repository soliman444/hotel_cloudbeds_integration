import json
import os

import requests
from cryptography.fernet import Fernet, InvalidToken

from odoo import api, fields, models, _
from odoo.exceptions import UserError

# PMS reference data only. Accounting endpoints such as
# internal-transaction-codes need an OAuth bearer token and are not called here.
PMS_IMPORTS = (
    ("hotel_details", "Hotel Details", "getHotelDetails", "propertyID"),
    ("payment_methods", "Payment Methods", "getPaymentMethods", "propertyID"),
    ("booking_sources", "Booking Sources", "getSources", "propertyIDs"),
    ("items", "Products and Services", "getItems", "propertyID"),
    ("item_categories", "Item Categories", "getItemCategories", "propertyID"),
    ("taxes_fees", "Taxes and Fees", "getTaxesAndFees", "propertyID"),
)
class CloudbedsCallError(UserError):
    def __init__(self, message, raw_response=False, status=0):
        super().__init__(message)
        self.raw_response = raw_response or False
        self.status = status


class HotelCloudbedsConnection(models.Model):
    _name = "hotel.cloudbeds.connection"
    _description = "Cloudbeds Connection"
    _order = "hotel_id, id"

    name = fields.Char(compute="_compute_name", store=True)
    active = fields.Boolean(default=True)
    hotel_id = fields.Many2one(
        "hotel.property",
        string="Hotel",
        required=True,
        ondelete="cascade",
        index=True,
    )
    property_id = fields.Char(
        string="Cloudbeds Property ID",
        related="hotel_id.cloudbeds_property_id",
        readonly=False,
        store=True,
    )
    auth_type = fields.Selection(
        [("api_key", "Cloudbeds API Key")],
        default="api_key",
        required=True,
        string="Authentication",
    )
    api_key_input = fields.Char(
        string="API Key",
        compute="_compute_api_key_input",
        inverse="_inverse_api_key_input",
        groups="hotel_cloudbeds_integration.group_hotel_manager",
    )
    api_key_encrypted = fields.Text(
        string="Encrypted API Key",
        copy=False,
        groups="hotel_cloudbeds_integration.group_hotel_manager",
    )
    api_key_configured = fields.Boolean(
        string="API Key Configured",
        compute="_compute_api_key_configured",
    )
    state = fields.Selection(
        [
            ("not_connected", "Not Connected"),
            ("connected", "Connected"),
            ("error", "Error"),
        ],
        default="not_connected",
        readonly=True,
        string="Connection Status",
    )
    last_test_at = fields.Datetime(readonly=True, string="Last Test")
    last_import_at = fields.Datetime(readonly=True, string="Last Configuration Import")
    last_message = fields.Text(readonly=True, string="Last Result")
    import_snapshot_ids = fields.One2many(
        "hotel.cloudbeds.import.snapshot",
        "connection_id",
        string="Import History",
        readonly=True,
    )

    _sql_constraints = [
        (
            "hotel_connection_unique",
            "unique(hotel_id)",
            "Only one Cloudbeds connection is allowed per hotel in this version.",
        ),
    ]

    @api.depends("hotel_id.name")
    def _compute_name(self):
        for rec in self:
            rec.name = rec.hotel_id.name or _("Cloudbeds Connection")

    def _compute_api_key_input(self):
        for rec in self:
            rec.api_key_input = False

    def _inverse_api_key_input(self):
        fernet = self._get_fernet()
        for rec in self:
            if rec.api_key_input:
                rec.api_key_encrypted = fernet.encrypt(
                    rec.api_key_input.encode("utf-8")
                ).decode("ascii")

    @api.depends("api_key_encrypted")
    def _compute_api_key_configured(self):
        for rec in self:
            rec.api_key_configured = bool(rec.api_key_encrypted)

    @api.model
    def _get_fernet(self):
        key = os.environ.get("CLOUDBEDS_FERNET_KEY")
        if not key:
            raise UserError(_("CLOUDBEDS_FERNET_KEY is missing from the Odoo container environment."))
        try:
            return Fernet(key.encode("ascii"))
        except Exception as exc:
            raise UserError(_("CLOUDBEDS_FERNET_KEY is invalid: %s") % exc) from exc

    def _get_api_key(self):
        self.ensure_one()
        if not self.api_key_encrypted:
            raise UserError(_("Enter and save the Cloudbeds API Key first."))
        try:
            return self._get_fernet().decrypt(
                self.api_key_encrypted.encode("ascii")
            ).decode("utf-8")
        except InvalidToken as exc:
            raise UserError(
                _("Could not decrypt the API key. Check that the original encryption key is unchanged.")
            ) from exc

    def _cloudbeds_get(self, endpoint, params):
        """Call a Cloudbeds PMS endpoint with the x-api-key header."""
        self.ensure_one()
        url = "https://api.cloudbeds.com/api/v1.2/%s" % endpoint
        headers = {
            "x-api-key": self._get_api_key(),
            "Accept": "application/json",
        }
        try:
            response = requests.get(url, headers=headers, params=params, timeout=(10, 30))
        except requests.exceptions.RequestException as exc:
            raise CloudbedsCallError(_("Could not reach Cloudbeds: %s") % exc) from exc

        raw_text = response.text or ""
        try:
            payload = response.json()
        except ValueError:
            payload = None
        raw_response = self._format_raw(payload, raw_text)

        if response.status_code >= 400:
            raise CloudbedsCallError(
                self._http_error_detail(response.status_code, payload),
                raw_response=raw_response,
                status=response.status_code,
            )
        if payload is None:
            raise CloudbedsCallError(
                _("Cloudbeds returned a response that was not valid JSON."),
                raw_response=raw_text,
                status=response.status_code,
            )
        if isinstance(payload, dict) and payload.get("success") is False:
            message = payload.get("message") or payload.get("error") or _("Unknown API error")
            raise CloudbedsCallError(
                _("Cloudbeds rejected the request: %s") % message,
                raw_response=raw_response,
                status=response.status_code,
            )
        return payload, raw_response

    @api.model
    def _format_raw(self, payload, raw_text):
        if payload is not None:
            return json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True)
        return raw_text or False

    @api.model
    def _http_error_detail(self, status, payload):
        detail = {
            401: _("Authentication failed. Check the API key."),
            403: _("Access denied. Check API scopes and Cloudbeds user permissions."),
            404: _("Property or endpoint not found. Check the Property ID."),
            429: _("Cloudbeds rate limit reached. Wait before trying again."),
        }.get(status, _("Cloudbeds returned HTTP %s.") % status)
        api_message = ""
        if isinstance(payload, dict):
            api_message = payload.get("message") or payload.get("error") or ""
        if api_message:
            return "%s (%s)" % (detail, api_message)
        return detail

    @api.model
    def _flatten_records(self, value):
        """Flatten nested lists while preserving dictionary records."""
        if isinstance(value, dict):
            return [value]
        if isinstance(value, list):
            result = []
            for item in value:
                result.extend(self._flatten_records(item))
            return result
        return []

    @api.model
    def _extract_dataset_records(self, dataset, payload):
        """Extract actual records from Cloudbeds response structures."""
        if not isinstance(payload, dict):
            return self._flatten_records(payload)
        data = payload.get("data", {})
        if dataset == "payment_methods":
            if isinstance(data, dict):
                return self._flatten_records(data.get("methods", []))
            return self._flatten_records(data)
        if dataset == "booking_sources":
            return self._flatten_records(data)
        if dataset == "hotel_details":
            if isinstance(data, dict):
                return [data] if data else []
            return self._flatten_records(data)
        if dataset == "taxes_fees" and isinstance(data, dict):
            records = []
            records.extend(self._flatten_records(data.get("taxes", [])))
            records.extend(self._flatten_records(data.get("fees", [])))
            if records:
                return records
        return self._flatten_records(data)

    @api.model
    def _count_records(self, dataset, payload):
        return len(self._extract_dataset_records(dataset, payload))

    @api.model
    def _dump_json(self, value):
        return json.dumps(value, ensure_ascii=False, indent=2)

    @api.model
    def _to_float(self, value, default=0.0):
        try:
            return float(value)
        except (TypeError, ValueError):
            return default

    def _get_latest_snapshot(self, dataset):
        self.ensure_one()
        snapshot = self.env["hotel.cloudbeds.import.snapshot"].search(
            [
                ("connection_id", "=", self.id),
                ("dataset", "=", dataset),
                ("state", "=", "success"),
            ],
            order="imported_at desc, id desc",
            limit=1,
        )
        if not snapshot:
            raise UserError(_("No successful import found for %s.") % dataset)
        return snapshot

    def _get_snapshot_records(self, dataset):
        snapshot = self._get_latest_snapshot(dataset)
        try:
            payload = json.loads(snapshot.raw_response or "{}")
        except (ValueError, TypeError) as exc:
            raise UserError(_("Invalid JSON in snapshot: %s") % dataset) from exc
        records = self._extract_dataset_records(dataset, payload)
        if snapshot.record_count != len(records):
            snapshot.record_count = len(records)
        return records

    def _sync_payment_methods(self):
        self.ensure_one()
        Method = self.env["hotel.payment.method"].with_context(active_test=False)
        existing = {
            rec.cloudbeds_code: rec
            for rec in Method.search([("hotel_id", "=", self.hotel_id.id)])
        }
        seen = set()
        for row in self._get_snapshot_records("payment_methods"):
            code = str(row.get("code") or "").strip()
            if not code:
                continue
            seen.add(code)
            values = {
                "name": row.get("name") or code,
                "hotel_id": self.hotel_id.id,
                "cloudbeds_code": code,
                "cloudbeds_method": row.get("method") or False,
                "card_types_json": self._dump_json(row.get("cardTypes") or []),
                "raw_data": self._dump_json(row),
                "active": True,
            }
            record = existing.get(code)
            if record:
                record.write(values)
            else:
                existing[code] = Method.create(values)
        stale = Method.search([
            ("hotel_id", "=", self.hotel_id.id),
            ("cloudbeds_code", "not in", list(seen) or [""]),
            ("active", "=", True),
        ])
        if stale:
            stale.write({"active": False})
        return len(seen)

    def _sync_booking_channels(self):
        self.ensure_one()
        Channel = self.env["hotel.booking.channel"].with_context(active_test=False)
        existing = {
            rec.cloudbeds_source_id: rec
            for rec in Channel.search([("hotel_id", "=", self.hotel_id.id)])
        }
        seen = set()
        collect_values = {"hotel", "channel"}
        for row in self._get_snapshot_records("booking_sources"):
            source_id = str(row.get("sourceID") or "").strip()
            if not source_id:
                continue
            seen.add(source_id)
            collect = row.get("paymentCollect") or False
            if collect not in collect_values:
                collect = False
            values = {
                "source_name": row.get("sourceName") or source_id,
                "hotel_id": self.hotel_id.id,
                "cloudbeds_source_id": source_id,
                "property_id": row.get("propertyID") or False,
                "is_third_party": bool(row.get("isThirdParty")),
                "payment_collect": collect,
                "commission": self._to_float(row.get("commission")),
                "taxes_json": self._dump_json(row.get("taxes") or []),
                "fees_json": self._dump_json(row.get("fees") or []),
                "raw_data": self._dump_json(row),
                "active": bool(row.get("status", True)),
            }
            record = existing.get(source_id)
            if record:
                record.write(values)
            else:
                existing[source_id] = Channel.create(values)
        stale = Channel.search([
            ("hotel_id", "=", self.hotel_id.id),
            ("cloudbeds_source_id", "not in", list(seen) or [""]),
            ("active", "=", True),
        ])
        if stale:
            stale.write({"active": False})
        return len(seen)

    def action_import_reference_data(self):
        """Create or update Odoo records from the latest saved PMS snapshots.

        This does not call Cloudbeds. Products, taxes, invoices, and journal
        entries are not created.
        """
        self.ensure_one()
        method_count = self._sync_payment_methods()
        channel_count = self._sync_booking_channels()
        summary = _(
            "Imported %s payment methods and %s booking sources from saved JSON."
        ) % (method_count, channel_count)
        self.write({"last_message": summary})
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Cloudbeds Reference Data"),
                "message": summary,
                "type": "success",
                "sticky": False,
            },
        }

    def _upsert_snapshot(self, dataset, label, state, record_count, raw_response, error_message):
        self.ensure_one()
        snapshot_model = self.env["hotel.cloudbeds.import.snapshot"]
        existing = snapshot_model.search(
            [("connection_id", "=", self.id), ("dataset", "=", dataset)],
            limit=1,
        )
        values = {
            "name": label,
            "state": state,
            "record_count": record_count,
            "imported_at": fields.Datetime.now(),
            "raw_response": raw_response or False,
            "error_message": error_message or False,
        }
        if existing:
            existing.write(values)
            return existing
        values.update({"connection_id": self.id, "dataset": dataset})
        return snapshot_model.create(values)

    def action_test_connection(self):
        self.ensure_one()
        if not self.property_id:
            raise UserError(_("Enter the actual Cloudbeds Property ID on the hotel first."))
        now = fields.Datetime.now()
        try:
            self._cloudbeds_get("getHotelDetails", {"propertyID": self.property_id})
        except UserError as exc:
            self.write({"state": "error", "last_test_at": now, "last_message": str(exc)})
            raise
        self.write({
            "state": "connected",
            "last_test_at": now,
            "last_message": _("Connection successful. Cloudbeds returned property details."),
        })
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Cloudbeds Connection"),
                "message": _("Connection successful."),
                "type": "success",
                "sticky": False,
            },
        }

    def action_import_configuration(self):
        """Import PMS reference data and keep one raw snapshot per dataset.

        Re-import updates the existing snapshot. No products, taxes, invoices,
        or journal entries are created. Accounting transaction codes are excluded.
        """
        self.ensure_one()
        if not self.property_id:
            raise UserError(_("Enter the actual Cloudbeds Property ID on the hotel first."))
        self._get_api_key()

        successes = 0
        failures = []
        rate_limited = False
        for dataset, label, endpoint, param_name in PMS_IMPORTS:
            if rate_limited:
                message = _("Skipped because Cloudbeds rate limit was reached.")
                self._upsert_snapshot(dataset, label, "failed", 0, False, message)
                failures.append("%s: %s" % (label, message))
                continue
            try:
                payload, raw_response = self._cloudbeds_get(
                    endpoint, {param_name: self.property_id}
                )
            except CloudbedsCallError as exc:
                self._upsert_snapshot(
                    dataset, label, "failed", 0, exc.raw_response, str(exc)
                )
                failures.append("%s: %s" % (label, exc))
                if exc.status == 429:
                    rate_limited = True
                continue
            count = self._count_records(dataset, payload)
            self._upsert_snapshot(dataset, label, "success", count, raw_response, False)
            successes += 1

        if successes and not failures:
            summary = _("Configuration imported. %s datasets updated.") % successes
            notification_type = "success"
            connection_state = "connected"
        elif successes:
            summary = _("Imported %s of %s datasets. Failed: %s") % (
                successes,
                len(PMS_IMPORTS),
                "; ".join(failures),
            )
            notification_type = "warning"
            connection_state = "connected"
        else:
            summary = _("Configuration import failed. %s") % "; ".join(failures)
            notification_type = "danger"
            connection_state = "error"

        self.write({
            "state": connection_state,
            "last_import_at": fields.Datetime.now(),
            "last_message": summary,
        })
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Cloudbeds Configuration Import"),
                "message": summary,
                "type": notification_type,
                "sticky": bool(failures),
                "next": self.action_view_import_history(),
            },
        }

    def action_view_import_history(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Import History"),
            "res_model": "hotel.cloudbeds.import.snapshot",
            "view_mode": "tree,form",
            "views": [
                (False, "tree"),
                (False, "form"),
            ],
            "target": "current",
            "domain": [
                ("connection_id", "=", self.id),
            ],
            "context": {
                "default_connection_id": self.id,
            },
        }
