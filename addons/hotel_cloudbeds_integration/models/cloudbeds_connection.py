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
        if dataset == "reservations":
            if isinstance(data, dict):
                return self._flatten_records(
                    data.get("reservations", [])
                )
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
        self.ensure_one()

        if self.state != "connected":
            raise UserError(
                _("Test the Cloudbeds connection successfully first.")
            )

        # All operations below use saved JSON snapshots.
        # No HTTP request is sent to Cloudbeds.

        payment_count = self._sync_payment_methods()
        channel_count = self._sync_booking_channels()

        category_result = self._sync_item_categories()
        product_result = self._sync_products()

        summary = _(
            "Reference Data Import Completed\n\n"
            "Payment Methods: %s\n"
            "Booking Sources: %s\n"
            "Odoo Categories Created: %s\n"
            "Category Mappings Updated: %s\n"
            "Odoo Products Created: %s\n"
            "Product Mappings Updated: %s\n"
            "Products Pending Review: %s"
        ) % (
            payment_count,
            channel_count,
            category_result["created"],
            category_result["updated"],
            product_result["created"],
            product_result["updated"],
            product_result["pending"],
        )

        self.write({
            "last_message": summary,
        })

        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Cloudbeds Reference Data"),
                "message": summary,
                "type": "success",
                "sticky": True,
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

    
    def _sync_item_categories(self):
        self.ensure_one()

        CategoryMapping = self.env[
            "hotel.item.category.mapping"
        ].with_context(active_test=False)

        rows = self._get_snapshot_records("item_categories")

        existing = {
            rec.cloudbeds_category_id: rec
            for rec in CategoryMapping.search([
                ("hotel_id", "=", self.hotel_id.id)
            ])
        }

        seen = set()

        for row in rows:
            category_id = str(row.get("categoryID") or "").strip()

            if not category_id:
                continue

            seen.add(category_id)

            values = {
                "hotel_id": self.hotel_id.id,
                "cloudbeds_category_id": category_id,
                "cloudbeds_category_name": row.get("categoryName") or category_id,
                "category_code": row.get("categoryCode") or False,
                "category_color": row.get("categoryColor") or False,
                "raw_data": self._dump_json(row),
                "active": True,
            }

            record = existing.get(category_id)

            if record:
                record.write(values)
            else:
                CategoryMapping.create(values)

        stale = CategoryMapping.search([
            ("hotel_id", "=", self.hotel_id.id),
            ("cloudbeds_category_id", "not in", list(seen) or [""]),
            ("active", "=", True),
        ])

        if stale:
            stale.write({"active": False})

        return len(seen)

    def _sync_products(self):
        self.ensure_one()

        ProductMapping = self.env[
            "hotel.product.mapping"
        ].with_context(active_test=False)

        CategoryMapping = self.env[
            "hotel.item.category.mapping"
        ]

        rows = self._get_snapshot_records("items")

        existing = {
            rec.cloudbeds_item_id: rec
            for rec in ProductMapping.search([
                ("hotel_id", "=", self.hotel_id.id)
            ])
        }

        seen = set()

        for row in rows:
            item_id = str(row.get("itemID") or "").strip()

            if not item_id:
                continue

            seen.add(item_id)

            category_id = str(row.get("categoryID") or "").strip()

            category = CategoryMapping.search([
                ("hotel_id", "=", self.hotel_id.id),
                ("cloudbeds_category_id", "=", category_id),
            ], limit=1) if category_id else False

            item_type = row.get("itemType") or "other"

            if item_type not in ("product", "service", "mealplan"):
                item_type = "other"

            values = {
                "hotel_id": self.hotel_id.id,
                "cloudbeds_item_id": item_id,
                "cloudbeds_item_name": row.get("name") or item_id,
                "item_code": row.get("itemCode") or False,
                "sku": row.get("sku") or False,
                "item_type": item_type,
                "cloudbeds_price": self._to_float(row.get("price")),
                "stock_inventory": bool(row.get("stockInventory")),
                "category_mapping_id": category.id if category else False,
                "raw_data": self._dump_json(row),
                "active": True,
            }

            record = existing.get(item_id)

            if record:
                record.write(values)
            else:
                ProductMapping.create(values)

        stale = ProductMapping.search([
            ("hotel_id", "=", self.hotel_id.id),
            ("cloudbeds_item_id", "not in", list(seen) or [""]),
            ("active", "=", True),
        ])

        if stale:
            stale.write({"active": False})

        return len(seen)

    
    def action_import_reference_data(self):
        self.ensure_one()

        if self.state != "connected":
            raise UserError(
                _("Test the Cloudbeds connection successfully first.")
            )

        # All operations use saved JSON snapshots.
        # No HTTP request is sent to Cloudbeds.

        payment_count = self._sync_payment_methods()
        channel_count = self._sync_booking_channels()

        category_result = self._sync_item_categories()
        product_result = self._sync_products()
        tax_result = self._sync_taxes()

        summary = _(
            "Reference Data Import Completed\n\n"
            "Payment Methods: %s\n"
            "Booking Sources: %s\n"
            "Odoo Categories Created: %s\n"
            "Category Mappings Updated: %s\n"
            "Odoo Products Created: %s\n"
            "Product Mappings Updated: %s\n"
            "Products Pending Review: %s\n"
            "Taxes Created: %s\n"
            "Taxes Updated: %s"
        ) % (
            payment_count,
            channel_count,
            category_result["created"],
            category_result["updated"],
            product_result["created"],
            product_result["updated"],
            product_result["pending"],
            tax_result["created"],
            tax_result["updated"],
        )

        self.write({
            "last_message": summary,
        })

        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Reference Data Import"),
                "message": summary,
                "type": "success",
                "sticky": True,
            },
        }

    
    def _sync_item_categories(self):
        self.ensure_one()

        Mapping = self.env["hotel.item.category.mapping"]
        ProductCategory = self.env["product.category"]

        rows = self._get_snapshot_records("item_categories")

        created = 0
        updated = 0

        for row in rows:
            category_id = str(row.get("categoryID") or "").strip()
            category_name = (row.get("categoryName") or "").strip()

            if not category_id or not category_name:
                continue

            mapping = Mapping.search([
                ("hotel_id", "=", self.hotel_id.id),
                ("cloudbeds_category_id", "=", category_id),
            ], limit=1)

            values = {
                "hotel_id": self.hotel_id.id,
                "cloudbeds_category_id": category_id,
                "cloudbeds_category_name": category_name,
                "category_code": row.get("categoryCode") or False,
                "category_color": row.get("categoryColor") or False,
                "raw_data": self._dump_json(row),
                "active": True,
            }

            if mapping and mapping.odoo_category_id:
                values["odoo_category_id"] = mapping.odoo_category_id.id

            else:
                # Reuse an existing Odoo category with the exact name.
                category = ProductCategory.search([
                    ("name", "=", category_name),
                    ("parent_id", "=", False),
                ], limit=1)

                # Create only when no exact category exists.
                if not category:
                    category = ProductCategory.create({
                        "name": category_name,
                    })
                    created += 1

                values["odoo_category_id"] = category.id

            if mapping:
                mapping.write(values)
                updated += 1
            else:
                Mapping.create(values)
                created += 1

        return {
            "created": created,
            "updated": updated,
        }

    def _get_odoo_product_type(self, cloudbeds_type):
        # Odoo 17 product.template types:
        # consu = Goods, service = Service.
        if cloudbeds_type in ("service", "mealplan"):
            return "service"

        # Cloudbeds product with stockInventory=False:
        # import as a non-tracked good, not a service.
        if cloudbeds_type == "product":
            return "consu"

        return "service"

    def _sync_products(self):
        self.ensure_one()

        Mapping = self.env["hotel.product.mapping"]
        ProductTemplate = self.env["product.template"]

        rows = self._get_snapshot_records("items")

        created = 0
        updated = 0
        pending = 0

        for row in rows:
            item_id = str(row.get("itemID") or "").strip()
            item_name = (row.get("name") or "").strip()

            if not item_id or not item_name:
                continue

            mapping = Mapping.search([
                ("hotel_id", "=", self.hotel_id.id),
                ("cloudbeds_item_id", "=", item_id),
            ], limit=1)

            category_id = str(row.get("categoryID") or "").strip()

            category_mapping = False

            if category_id:
                category_mapping = self.env[
                    "hotel.item.category.mapping"
                ].search([
                    ("hotel_id", "=", self.hotel_id.id),
                    ("cloudbeds_category_id", "=", category_id),
                ], limit=1)

            values = {
                "hotel_id": self.hotel_id.id,
                "cloudbeds_item_id": item_id,
                "cloudbeds_item_name": item_name,
                "item_code": row.get("itemCode") or False,
                "sku": row.get("sku") or False,
                "item_type": (
                    row.get("itemType")
                    if row.get("itemType") in (
                        "product", "service", "mealplan"
                    )
                    else "other"
                ),
                "cloudbeds_price": self._to_float(row.get("price")),
                "stock_inventory": bool(row.get("stockInventory")),
                "category_mapping_id": (
                    category_mapping.id if category_mapping else False
                ),
                "raw_data": self._dump_json(row),
                "active": True,
            }

            # Keep an existing manual Odoo product mapping.
            product = mapping.product_id if mapping else False

            if not product:
                # Reuse only an unambiguous exact-name match.
                matches = ProductTemplate.search([
                    ("name", "=", item_name),
                    ("active", "=", True),
                ], limit=2)

                if len(matches) == 1:
                    product = matches.product_variant_id

                elif len(matches) > 1:
                    # Do not guess between duplicate Odoo products.
                    pending += 1

                else:
                    product_values = {
                        "name": item_name,
                        "type": self._get_odoo_product_type(
                            row.get("itemType")
                        ),
                        "sale_ok": True,
                        "purchase_ok": False,
                    }

                    if (
                        category_mapping
                        and category_mapping.odoo_category_id
                    ):
                        product_values["categ_id"] = (
                            category_mapping.odoo_category_id.id
                        )

                    template = ProductTemplate.create(product_values)
                    product = template.product_variant_id
                    created += 1

            if product:
                values["product_id"] = product.id
                values["mapping_status"] = "mapped"
            else:
                values["mapping_status"] = "pending"

            if mapping:
                mapping.write(values)
                updated += 1
            else:
                Mapping.create(values)
                updated += 1

        return {
            "created": created,
            "updated": updated,
            "pending": pending,
        }
    
    def _sync_taxes(self):
        self.ensure_one()

        TaxMapping = self.env["hotel.tax.mapping"]

        rows = self._get_snapshot_records("taxes_fees")

        created = 0
        updated = 0

        for row in rows:

            # Import taxes only.
            # Fees such as Service Charges are intentionally excluded.
            if row.get("type") != "tax":
                continue

            tax_id = str(row.get("taxID") or "").strip()

            if not tax_id:
                continue

            mapping = TaxMapping.search([
                ("hotel_id", "=", self.hotel_id.id),
                ("cloudbeds_tax_id", "=", tax_id),
            ], limit=1)

            values = {
                "hotel_id": self.hotel_id.id,
                "cloudbeds_tax_id": tax_id,
                "cloudbeds_tax_name": row.get("name") or tax_id,
                "cloudbeds_code": row.get("code") or False,
                "amount": self._to_float(row.get("amount")),
                "amount_type": row.get("amountType") or False,
                "inclusive_or_exclusive": (
                    row.get("inclusiveOrExclusive") or False
                ),
                "cloudbeds_kind": row.get("kind") or False,
                "raw_data": self._dump_json(row),
                "active": not bool(row.get("isDeleted")),
            }

            if mapping:
                mapping.write(values)
                updated += 1
            else:
                TaxMapping.create(values)
                created += 1

        return {
            "created": created,
            "updated": updated,
        }

    
    def _get_reservation_value(self, row, *keys):
        for key in keys:
            value = row.get(key)
            if value not in (None, ""):
                return value
        return False

    def _sync_reservation_records(self, rows):
        self.ensure_one()

        Reservation = self.env["hotel.reservation"]

        created = 0
        updated = 0

        for row in rows:
            reservation_id = str(
                self._get_reservation_value(
                    row,
                    "reservationID",
                    "reservationId",
                ) or ""
            ).strip()

            if not reservation_id:
                continue

            guest = self._get_reservation_value(
                row,
                "guestName",
                "guest_name",
            )

            guest_id = self._get_reservation_value(
                row,
                "guestID",
                "guestId",
            )

            source_id = self._get_reservation_value(
                row,
                "sourceID",
                "sourceId",
            )

            check_in = self._get_reservation_value(
                row,
                "startDate",
                "checkIn",
                "checkInDate",
            )

            check_out = self._get_reservation_value(
                row,
                "endDate",
                "checkOut",
                "checkOutDate",
            )

            status = self._get_reservation_value(
                row,
                "status",
            )

            values = {
                "hotel_id": self.hotel_id.id,
                "connection_id": self.id,
                "reservation_id": reservation_id,
                "reservation_status": str(status or ""),
                "guest_name": str(guest or ""),
                "guest_cloudbeds_id": str(guest_id or ""),
                "source_id": str(source_id or ""),
                "check_in_date": check_in or False,
                "check_out_date": check_out or False,
                "cloudbeds_balance": self._to_float(
                    row.get("balance")
                ),
                "financial_data_status": "unknown",
                "raw_data": self._dump_json(row),
                "imported_at": fields.Datetime.now(),
            }

            record = Reservation.search([
                ("hotel_id", "=", self.hotel_id.id),
                ("reservation_id", "=", reservation_id),
            ], limit=1)

            if record:
                record.write(values)
                updated += 1
            else:
                Reservation.create(values)
                created += 1

        return {
            "created": created,
            "updated": updated,
        }

    def action_import_checked_in_reservations(self):
        self.ensure_one()

        if self.state != "connected":
            raise UserError(
                _("Test the Cloudbeds connection first.")
            )

        if not self.property_id:
            raise UserError(
                _("Cloudbeds Property ID is required.")
            )

        all_rows = []
        page_number = 1
        page_size = 100

        while True:
            payload, raw_response = self._cloudbeds_get(
                "getReservations",
                {
                    "propertyID": self.property_id,
                    "status": "checked_in",
                    "includeGuestsDetails": "true",
                    "includeAllRooms": "true",
                    "pageNumber": page_number,
                    "pageSize": page_size,
                },
            )

            rows = self._extract_dataset_records(
                "reservations",
                payload,
            )

            all_rows.extend(rows)

            if len(rows) < page_size:
                break

            page_number += 1

            if page_number > 100:
                raise UserError(
                    _("Reservation import stopped after 100 pages. "
                      "Please narrow the import period.")
                )

        result = self._sync_reservation_records(all_rows)

        message = _(
            "Checked-in reservations imported.\n"
            "Created: %s\n"
            "Updated: %s"
        ) % (
            result["created"],
            result["updated"],
        )

        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Reservations Import"),
                "message": message,
                "type": "success",
                "sticky": True,
            },
        }
