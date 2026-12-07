{
    "name": "Hotel Cloudbeds Integration",
    "version": "17.0.4.0.0",
    "category": "Services/Hotel",
    "summary": "Multi-hotel Cloudbeds integration",
    "license": "LGPL-3",
    "depends": [
        "base",
        "account",
    ],
    "external_dependencies": {
        "python": [
            "requests",
            "cryptography",
        ],
    },
    "data": [
        "security/hotel_security.xml",
        "security/ir.model.access.csv",
        "views/hotel_property_views.xml",
        "views/cloudbeds_connection_views.xml",
        "views/cloudbeds_import_views.xml",
        "views/hotel_reference_views.xml",
    ],
    "application": True,
    "installable": True,
}
