"""Synthetic Nexus records shared by the ingestion command and Replay."""

from datetime import datetime, timezone

from .models import IngestRequest

PROJECT = "Nexus international expansion"
PROPOSAL = ("For international expansion, enable automatic retries for partner order submissions. "
            "Regional demand is expected to increase as two pilot markets come online. "
            "Use a staged rollout and review queue depth with operations.")
NEGATIVE = "Update the employee cafeteria menu and replace the printed signs next week."


def record(department, title, kind, project, day, content, visibility="ORGANIZATION"):
    return department, IngestRequest(
        title=title, team=department, doc_type=kind, project=project,
        doc_date=datetime(2025, 11, day, tzinfo=timezone.utc), content=content, visibility=visibility,
    )


BASE = [
    record("engineering", "INC-419 · Duplicate payment capture", "postmortem", "Payments", 2,
           "Incident timeline: the payment gateway briefly returned timeouts during settlement. "
           "Automatic retries caused duplicate payment transactions. Support reversed the extra charges after reconciliation. "
           "The first experiment increased the retry delay but duplicates remained."),
    record("product", "Logistics incident debrief", "postmortem", "Logistics", 3,
           "The dispatch desk saw repeat fulfillment requests after a broker recovery. "
           "Idempotency keys prevented duplicate shipments during message redelivery. "
           "\nPrecondition: Shared transaction storage."),
    record("engineering", "Fulfillment gateway trial", "experience", "Fulfillment gateway", 4,
           "Trial notes: operations supplied the broker replay samples and engineering instrumented the handler. "
           "Idempotency keys prevented duplicate fulfillment requests during message redelivery. "
           "\nPrecondition: Shared transaction storage.\nThe trial did not cover regional failover."),
    record("finance", "FY26 pilot funding approval", "text", PROJECT, 5,
           "Finance approves pilot-only funding for the first launch region. Monthly budget cap is 3000 USD/month. "
           "The larger reservation request was declined pending a revised demand forecast."),
    record("security", "Interim cloud policy", "policy", PROJECT, 6,
           "Managed services are prohibited. This interim control remains in effect until the supplier assessment is signed."),
    record("engineering", "Architecture review · Migration decision", "decision", PROJECT, 7,
           "Managed services are prohibited. Engineering rejected a managed database migration that costs 4000 USD/month. "
           "The review also noted the approved cap was below the estimate. Disaster recovery and contract review remain open."),
    record("engineering", "Capacity measurements", "text", PROJECT, 8,
           "Load lab handoff: the trial ran with the same worker allocation as the live pilot. "
           "Database ceiling was 100 connections."),
    record("engineering", "Infrastructure capacity", "decision", PROJECT, 9,
           "The capacity decision supports the initial regional launch envelope. Recheck after any change to the ceiling."
           "\nDepends on: db.max_connections"),
    record("product", "Regional rollout", "decision", PROJECT, 10,
           "Launch committee minutes: gate each additional market on the engineering capacity review."
           "\nDepends on: Infrastructure capacity"),
    record("product", "Partner support readiness", "decision", PROJECT, 11,
           "Operations will staff partner support after the rollout gate is reviewed."
           "\nDepends on: Regional rollout"),
    record("security", "International launch controls", "policy", "Security controls", 12,
           "For international expansion, a data residency assessment is mandatory. "
           "The assessment records storage regions, subprocessors, transfer paths, and the named approval owner."),
    record("security", "Restricted export assessment", "policy", PROJECT, 13,
           "For international expansion, a restricted partner export assessment is mandatory. "
           "Distribution is limited to the Security review owner.", "PRIVATE"),
    record("product", "Demand forecast · November review", "text", PROJECT, 14,
           "Partner onboarding forecasts higher order traffic in two additional markets. The launch team will use pilot "
           "demand and queue measurements to set the next review date."),
]

UPDATES = [
    record("finance", "Revised pilot funding approval", "text", PROJECT, 17,
           "Finance approved the updated pilot funding after the forecast review. Monthly budget cap is 5000 USD/month. "
           "This excludes backup storage and regional failover testing."),
    record("security", "Managed cloud policy revision", "policy", PROJECT, 18,
           "Managed services are now allowed. The approved service tier is subject to contract and residency review."),
    record("engineering", "Capacity change record", "text", PROJECT, 19,
           "The capacity team completed the pilot database upgrade and reran the saturation test. "
           "Database ceiling was 180 connections."),
]

FINAL = [record("product", "Expansion proposal · Partner orders", "proposal", PROJECT, 20, PROPOSAL)]
