from .auth import Identity
from .evidence import can_read_document, verified_citation
from .models import IntelligenceItem, Verdict, now_utc


def route_revision_impacts(store, changed_document):
    """Evaluate rejected decisions from the authorized recipient's perspective."""
    cutoff = now_utc()
    for alternative in store.alternatives.values():
        if alternative.organization_id != changed_document.organization_id or not alternative.owner_user_id:
            continue
        if alternative.project != changed_document.project:
            continue
        actor = Identity(alternative.owner_user_id, frozenset({"member"}),
                         alternative.organization_id, alternative.department_id)

        def visible(citation):
            document = store.documents.get(citation.document_id)
            return (document is not None and can_read_document(document, actor)
                    and document.doc_date <= cutoff and bool(verified_citation(document, citation.quote)))

        if not visible(alternative.citation):
            continue
        policy_key = alternative.blocker_key
        budget_key = "budget.monthly_cap"
        relevant_keys = {policy_key, budget_key} if alternative.estimated_cost is not None else {policy_key}
        revisions = [revision for revision in store.premises
                     if revision.organization_id == actor.organization_id
                     and revision.key in relevant_keys and revision.evidence and visible(revision.evidence)
                     and revision.known_at <= cutoff and revision.valid_from <= cutoff
                     and (revision.valid_to is None or cutoff < revision.valid_to)
                     and revision.scope.project == alternative.project
                     and all(getattr(revision.scope, field) in (None, getattr(alternative.scope, field))
                             for field in ("service", "environment", "resource"))]
        if changed_document.id != alternative.citation.document_id and not any(
            revision.evidence.document_id == changed_document.id for revision in revisions
        ):
            continue
        latest = {}
        for revision in sorted(revisions, key=lambda item: (item.scope.specificity(), item.valid_from, item.known_at, item.id)):
            latest[revision.key] = revision
        if changed_document.id != alternative.citation.document_id and not any(
            revision.evidence.document_id == changed_document.id for revision in latest.values()
        ):
            continue
        ownership = {"organization_id": actor.organization_id, "department_id": actor.department_id,
                     "owner_user_id": actor.name}
        citations = [alternative.citation, *(item.evidence for item in latest.values()
                    if item.evidence.document_id != alternative.citation.document_id)]
        if len(citations) < 2:
            continue
        eligible = policy_key in latest and latest[policy_key].value != alternative.blocker_value
        if alternative.estimated_cost is not None:
            eligible = eligible and budget_key in latest and alternative.estimated_cost <= latest[budget_key].value
        for mechanism in ("BUTTERFLY", "REWIND") if eligible else ("BUTTERFLY",):
            if any(item.mechanism == mechanism and item.affected_ids == [alternative.id]
                   and {(c.document_id, c.quote) for c in item.citations} == {(c.document_id, c.quote) for c in citations}
                   for item in store.intelligence):
                continue
            store.intelligence.append(IntelligenceItem(
                **ownership, mechanism=mechanism, verdict=Verdict.VERIFY,
                title=f"Reconsider: {alternative.title}" if mechanism == "REWIND" else "A decision dependency changed",
                detail=("The shared policy and any recorded budget prerequisites support reconsideration."
                        if mechanism == "REWIND" else "Review the revised premise against the original decision."),
                citations=citations, affected_ids=[alternative.id],
            ))
