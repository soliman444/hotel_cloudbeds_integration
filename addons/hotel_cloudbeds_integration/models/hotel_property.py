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
