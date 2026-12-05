"""Independent synthetic sources and reviewed Extraction targets."""


def fact(quote, text=None):
    return {"text": text or quote, "evidence_span": quote}


def premise(key, value, unit, quote):
    return {"key": key, "value": value, "unit": unit, "evidence_span": quote}


def facts(field, *quotes):
    return {field: [fact(quote) for quote in quotes]}


def revision(key, value, unit, quote, *, outcome_status="unknown"):
    return {"premises": [premise(key, value, unit, quote)], "outcome_status": outcome_status}


def failure(quote):
    return {"failure_mechanism": fact(quote), "outcome_status": "failure"}


def solution(quote, precondition):
    return {"solution_mechanism": fact(quote), **facts("preconditions", precondition), "outcome_status": "success"}


TRAIN = [
    ("antibody", "repeat", "A badge reader replayed an old unlock command and opened the turnstile twice.",
     failure("A badge reader replayed an old unlock command and opened the turnstile twice.")),
    ("antibody", "safe-lookalike", "The report mentions unlock retries. The team observed no duplicate openings.", {}),
    ("antibody", "ambiguous", "The team suspects clock drift, but the event log has not been recovered.", {}),
    ("antibody", "changed-premise", "After the firmware revision, the reader supports up to 240 concurrent connections.",
     {}),
    ("antibody", "explicit-limit", "For the parts catalog, the database now accepts at most 216 connections.",
     revision("db.max_connections", 216, "connections", "the database now accepts at most 216 connections")),
    ("rewind", "resolved-blocker", "Purchased managed services are now permitted. The monitoring rollout remains subject to a vendor review.",
     {"premises": [premise("cloud.managed_services_allowed", True, None, "Purchased managed services are now permitted.")],
      **facts("preconditions", "The monitoring rollout remains subject to a vendor review.")}),
    ("rewind", "changed-budget", "After the renewal, the team approved a monthly spending ceiling of 8700 USD per month.",
     revision("budget.monthly_cap", 8700, "USD/month", "the team approved a monthly spending ceiling of 8700 USD per month")),
    ("rewind", "blocked", "Managed services are prohibited. The team rejected the hosted search proposal.",
     {"premises": [premise("cloud.managed_services_allowed", False, None, "Managed services are prohibited.")],
      "actions": [{**fact("The team rejected the hosted search proposal."), "role": "rejected"}]}),
    ("rewind", "ambiguous", "Procurement expects the budget may reach 9100 USD per month. Approval remains pending.", {}),
    ("rewind", "unrelated", "The office supply contract moved to a different vendor.", {}),
    ("butterfly", "documented-edge", "The kiosk rollout depends on the print queue capacity decision.",
     facts("dependencies", "The kiosk rollout depends on the print queue capacity decision.")),
    ("butterfly", "multi-edge", "Stock reconciliation depends on the scan importer. The scan importer depends on the warehouse link.",
     facts("dependencies", "Stock reconciliation depends on the scan importer.", "The scan importer depends on the warehouse link.")),
    ("butterfly", "safe-lookalike", "Data export and the billing review took place in the same meeting.", {}),
    ("butterfly", "changed-premise", "The partner API now has a hard rate limit of 1900 requests per minute.",
     revision("api.rate_limit", 1900, "requests/minute", "The partner API now has a hard rate limit of 1900 requests per minute.")),
    ("butterfly", "ambiguous", "A dependency on the backup link is proposed but has not been accepted.", {}),
    ("bridge", "success", "Deduplication by receipt ID prevented repeat refunds. This requires persistent receipt IDs across retries.",
     solution("Deduplication by receipt ID prevented repeat refunds.", "This requires persistent receipt IDs across retries.")),
    ("bridge", "incompatible", "Successful key-based deduplication required a shared token store. The isolated venue has no shared token store.",
     {"solution_mechanism": fact("Successful key-based deduplication required a shared token store."),
      **facts("preconditions", "Successful key-based deduplication required a shared token store."),
      "operating_context": fact("The isolated venue has no shared token store."), "outcome_status": "success"}),
    ("bridge", "unproven", "The desk is considering an event ledger but has not tried the approach.", {}),
    ("bridge", "different-context", "Checksum verification prevented corrupt package delivery. This requires a signed manifest.",
     solution("Checksum verification prevented corrupt package delivery.", "This requires a signed manifest.")),
    ("bridge", "failed-experiment", "Increasing the retry delay did not eliminate duplicate permits.",
     {"actions": [{**fact("Increasing the retry delay did not eliminate duplicate permits."), "role": "failed"}],
      "outcome_status": "failure"}),
    ("blindspot", "required", "Before connecting a payment terminal, a tamper inspection is mandatory.",
     facts("requirements", "Before connecting a payment terminal, a tamper inspection is mandatory.")),
    ("blindspot", "ambiguous", "The council discussed whether a carrier review should be required.", {}),
    ("blindspot", "unrelated", "The front desk publishes a daily accessibility bulletin.", {}),
    ("blindspot", "scoped-requirement", "For cold-chain relocation, a calibration certificate must be documented.",
     facts("requirements", "For cold-chain relocation, a calibration certificate must be documented.")),
    ("blindspot", "optional", "Reviewers may ask for a floor plan as supporting material.", {}),
]


HOLDOUT = [
    ("antibody", "repeat", "Replaying an expired permit event allocated a second parking bay.",
     failure("Replaying an expired permit event allocated a second parking bay.")),
    ("antibody", "ambiguous", "A network flap might explain the reservation mismatch. The cause is unconfirmed.", {}),
    ("antibody", "canonical-unit", "The permit API enforces a limit of 13 requests per second.",
     revision("api.rate_limit", 13, "requests/second", "The permit API enforces a limit of 13 requests per second.")),
    ("rewind", "changed-budget", "The infirmary signed off on a monthly expenditure limit of 6300 USD per month.",
     revision("budget.monthly_cap", 6300, "USD/month", "The infirmary signed off on a monthly expenditure limit of 6300 USD per month.")),
    ("rewind", "blocked", "External managed services are not allowed within the archive.",
     revision("cloud.managed_services_allowed", False, None, "External managed services are not allowed within the archive.")),
    ("rewind", "ambiguous", "The museum discussed 7600 USD per month as a possible funding level.", {}),
    ("butterfly", "documented-edge", "The baggage demonstrator requires the radio infrastructure decision.",
     facts("dependencies", "The baggage demonstrator requires the radio infrastructure decision.")),
    ("butterfly", "changed-premise", "The media archive database has a ceiling of 172 connections.",
     revision("db.max_connections", 172, "connections", "The media archive database has a ceiling of 172 connections.")),
    ("butterfly", "safe-lookalike", "The camera installation and elevator inspection were logged together.", {}),
    ("bridge", "success", "A tombstone ledger stopped duplicate library returns. Persistent item identifiers are required.",
     solution("A tombstone ledger stopped duplicate library returns.", "Persistent item identifiers are required.")),
    ("bridge", "incompatible", "A central lock prevented repeat badge issuance. Shared lock ownership is required. The mobile desk cannot use a shared lock.",
     {**solution("A central lock prevented repeat badge issuance.", "Shared lock ownership is required."),
      "operating_context": fact("The mobile desk cannot use a shared lock.")}),
    ("bridge", "unproven", "The utility will try partition keys when the new controller arrives.", {}),
    ("blindspot", "required", "For inter-island freight, a route safety certificate is mandatory.",
     facts("requirements", "For inter-island freight, a route safety certificate is mandatory.")),
    ("blindspot", "optional", "A committee member recommended checking warehouse signage.", {}),
    ("blindspot", "scoped-requirement", "Before adopting new lighting, an emergency test must be performed.",
     facts("requirements", "Before adopting new lighting, an emergency test must be performed.")),
]
