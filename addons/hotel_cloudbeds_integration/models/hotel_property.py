from odoo import api, fields, models
from odoo.exceptions import ValidationError


class HotelProperty(models.Model):
    _name = "hotel.property"
    _description = "Hotel Property"
    _order = "name"

    name = fields.Char(string="Hotel Name", required=True)
    code = fields.Char(string="Hotel Code", required=True, copy=False)
    active = fields.Boolean(default=True)
    company_id = fields.Many2one("res.company", string="Legal Company", required=True,
                                 default=lambda self: self.env.company, index=True)
    currency_id = fields.Many2one("res.currency", string="Operating Currency")
    cloudbeds_property_id = fields.Char(string="Cloudbeds Property ID", copy=False, index=True)
    analytic_account_id = fields.Many2one("account.analytic.account", string="Analytic Account",
                                          check_company=True)
    cloudbeds_connection_ids = fields.One2many("hotel.cloudbeds.connection", "hotel_id",
                                               string="Cloudbeds Connections")
    notes = fields.Text(string="Notes")

    # Revenue Accounts

    room_revenue_account_id = fields.Many2one(
        "account.account",
        string="Room Revenue Account",
        check_company=True,
        domain="[('company_id', '=', company_id), "
               "('account_type', 'in', ['income', 'income_other'])]",
    )

    restaurant_revenue_account_id = fields.Many2one(
        "account.account",
        string="Restaurant Revenue Account",
        check_company=True,
        domain="[('company_id', '=', company_id), "
               "('account_type', 'in', ['income', 'income_other'])]",
    )

    cafe_revenue_account_id = fields.Many2one(
        "account.account",
        string="Cafe Revenue Account",
        check_company=True,
        domain="[('company_id', '=', company_id), "
               "('account_type', 'in', ['income', 'income_other'])]",
    )

    laundry_revenue_account_id = fields.Many2one(
        "account.account",
        string="Laundry Revenue Account",
        check_company=True,
        domain="[('company_id', '=', company_id), "
               "('account_type', 'in', ['income', 'income_other'])]",
    )

    other_services_revenue_account_id = fields.Many2one(
        "account.account",
        string="Other Services Revenue Account",
        check_company=True,
        domain="[('company_id', '=', company_id), "
               "('account_type', 'in', ['income', 'income_other'])]",
    )

    room_upgrade_revenue_account_id = fields.Many2one(
        "account.account",
        string="Room Upgrade Revenue Account",
        check_company=True,
        domain="[('company_id', '=', company_id), "
               "('account_type', 'in', ['income', 'income_other'])]",
    )

    extra_bed_revenue_account_id = fields.Many2one(
        "account.account",
        string="Extra Bed Revenue Account",
        check_company=True,
        domain="[('company_id', '=', company_id), "
               "('account_type', 'in', ['income', 'income_other'])]",
    )

    damage_revenue_account_id = fields.Many2one(
        "account.account",
        string="Damage Revenue Account",
        check_company=True,
        domain="[('company_id', '=', company_id), "
               "('account_type', 'in', ['income', 'income_other'])]",
    )

    # Receivable Accounts

    guest_receivable_account_id = fields.Many2one(
        "account.account",
        string="Guest Receivable Account",
        check_company=True,
        domain="[('company_id', '=', company_id), "
               "('account_type', '=', 'asset_receivable')]",
    )

    platform_receivable_account_id = fields.Many2one(
        "account.account",
        string="Platform Receivable Account",
        check_company=True,
        domain="[('company_id', '=', company_id), "
               "('account_type', '=', 'asset_receivable')]",
    )

    other_receivable_account_id = fields.Many2one(
        "account.account",
        string="Other Receivable Account",
        check_company=True,
        domain="[('company_id', '=', company_id), "
               "('account_type', '=', 'asset_receivable')]",
    )

    
    unallocated_collection_account_id = fields.Many2one(
        "account.account",
        string="Unallocated Collection Receivable",
        check_company=True,
        domain="[('company_id', '=', company_id), "
               "('account_type', '=', 'asset_current'), "
               "('reconcile', '=', True)]",
        help="Temporary receivable account for unresolved collection balances.",
    )



    # Accounting Journals

    bank_journal_ids = fields.Many2many(
        "account.journal",
        "hotel_property_bank_journal_rel",
        "hotel_id",
        "journal_id",
        string="Bank Journals",
        check_company=True,
        domain="[('company_id', '=', company_id), "
               "('type', '=', 'bank')]",
    )

    cash_journal_id = fields.Many2one(
        "account.journal",
        string="Cash Journal",
        check_company=True,
        domain="[('company_id', '=', company_id), "
               "('type', '=', 'cash')]",
    )

    credit_card_journal_id = fields.Many2one(
        "account.journal",
        string="Credit Card Journal",
        check_company=True,
        domain="[('company_id', '=', company_id), "
               "('type', 'in', ['bank', 'cash'])]",
    )

    platform_settlement_journal_id = fields.Many2one(
        "account.journal",
        string="Platform Settlement Journal",
        check_company=True,
        domain="[('company_id', '=', company_id)]",
    )

    adjustment_journal_id = fields.Many2one(
        "account.journal",
        string="General Adjustment Journal",
        check_company=True,
        domain="[('company_id', '=', company_id), "
               "('type', '=', 'general')]",
    )

    # Payment and Tax Configuration

    guest_advance_policy = fields.Selection(
        [
            ("partner_credit", "Guest Credit Balance"),
        ],
        string="Guest Advance Policy",
        default="partner_credit",
        required=True,
    )

    default_sales_tax_id = fields.Many2one(
        "account.tax",
        string="Default Sales Tax",
        check_company=True,
        domain="[('company_id', '=', company_id), "
               "('type_tax_use', '=', 'sale')]",
    )

    # Revenue Recognition Policy

    revenue_recognition_trigger = fields.Selection(
        [
            ("checkin", "At Check-in"),
        ],
        string="Revenue Recognition Trigger",
        default="checkin",
        required=True,
    )

    revenue_recognition_method = fields.Selection(
        [
            ("full_reservation", "Full Reservation Amount"),
        ],
        string="Revenue Recognition Method",
        default="full_reservation",
        required=True,
    )


    _sql_constraints = [
        ("hotel_code_company_unique", "unique(code, company_id)",
         "The hotel code must be unique within the legal company."),
    ]

    @api.constrains("analytic_account_id", "company_id")
    def _check_analytic_account_company(self):
        for record in self:
            analytic = record.analytic_account_id
            if analytic and analytic.company_id and analytic.company_id != record.company_id:
                raise ValidationError("The analytic account must belong to the selected company.")
