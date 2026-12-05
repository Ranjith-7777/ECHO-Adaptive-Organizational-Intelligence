"""Frozen evaluation-only cases. Never pass these targets to a provider."""

from corpus import fact, facts, failure, solution, revision

INDEPENDENT = [
    ("antibody", "causal", "The claims terminal replayed the import and generated duplicate reimbursement records.",
     failure("The claims terminal replayed the import and generated duplicate reimbursement records.")),
    ("antibody", "uncertain", "A ferry scanner might have replayed the check-in, but the duplicate report is unconfirmed.", {}),
    ("antibody", "current-cap", "The reservation database now has a hard limit of 143 concurrent connections.",
     revision("db.max_connections", 143, "connections", "The reservation database now has a hard limit of 143 concurrent connections.")),
    ("rewind", "approval", "Managed services are now permitted in the science annex.",
     revision("cloud.managed_services_allowed", True, None, "Managed services are now permitted in the science annex.")),
    ("rewind", "revised-funding", "Treasury approved a monthly budget cap of 7150 USD per month for the reading room.",
     revision("budget.monthly_cap", 7150, "USD/month", "Treasury approved a monthly budget cap of 7150 USD per month for the reading room.")),
    ("rewind", "speculation", "The finance committee discussed a possible monthly ceiling of 8300 USD per month; it is not yet approved.", {}),
    ("butterfly", "edge", "The kiln dashboard depends on the humidity sensor migration.",
     facts("dependencies", "The kiln dashboard depends on the humidity sensor migration.")),
    ("butterfly", "canonical-rate", "The air quality API enforces a limit of 17 requests per second.",
     revision("api.rate_limit", 17, "requests/second", "The air quality API enforces a limit of 17 requests per second.")),
    ("butterfly", "unrelated", "The camera team filed its inspection beside the cooling maintenance note.", {}),
    ("bridge", "validated-transfer", "Deduplication by ticket number prevented duplicate voucher redemptions. Persistent ticket identifiers are required.",
     solution("Deduplication by ticket number prevented duplicate voucher redemptions.", "Persistent ticket identifiers are required.")),
    ("bridge", "incompatibility", "An atomic ledger stopped duplicate seat allocation. All regions must share that ledger. The satellite kiosk is offline.",
     {**solution("An atomic ledger stopped duplicate seat allocation.", "All regions must share that ledger."),
      "operating_context": fact("The satellite kiosk is offline.")}),
    ("bridge", "conditional", "A single-use voucher might prevent duplicate registrations, but the idea has never been tested.", {}),
    ("blindspot", "mandatory", "Before opening a rotating exhibit, a lift inspection is mandatory.",
     facts("requirements", "Before opening a rotating exhibit, a lift inspection is mandatory.")),
    ("blindspot", "optional", "A curator suggested checking the tour handouts during the next team meeting.", {}),
    ("blindspot", "scoped", "For rooftop installations, a wind loading assessment must be completed.",
     facts("requirements", "For rooftop installations, a wind loading assessment must be completed.")),
]
