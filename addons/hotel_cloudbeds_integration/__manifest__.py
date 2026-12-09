
{
    "name": "Hotel Cloudbeds Integration",
    "version": "17.0.13.0.0",
    "category": "Services/Hotel",
    "summary": "Multi-hotel Cloudbeds integration",
    "license": "LGPL-3",
    "depends": [
        "base",
        "account",
        "product",
    ],
    "external_dependencies": {
        "python": ["requests", "cryptography"],
    },
    "data": [
        "security/hotel_security.xml",
        "security/ir.model.access.csv",
        "views/hotel_property_views.xml",
        "views/cloudbeds_connection_views.xml",
        "views/cloudbeds_import_views.xml",
        "views/hotel_reference_views.xml",
        "views/hotel_mapping_views.xml",
        "views/hotel_tax_mapping_views.xml",
        "views/hotel_reservation_views.xml",
        "views/hotel_revenue_views.xml",
    ],
    "application": True,
    "installable": True,
}
