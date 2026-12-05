"""Route premise changes through authorized, explicitly documented relationships."""

import re
from collections import deque
from itertools import islice

from .auth import Identity, LEGACY
from .evidence import authorized_view, verified_citation
from .models import Scope, now_utc
from .proactive import save_alert
from .registry import PREMISE_REGISTRY


DEPENDENCY = re.compile(r"^Depends on:\s*(.+?)\s*$", re.I | re.M)
BUDGET = "budget.monthly_cap"


def scope_for(document):
    return Scope(organization="nexus" if document.organization_id == LEGACY else document.organization_id,
                 project=document.project, service=document.service, environment=document.environment, resource=document.resource)


def revisions_for(view, key, scope, cutoff):
    return sorted((rev for rev in view.premises if rev.key == key and rev.scope.project == scope.project
                   and rev.valid_from <= cutoff and (rev.valid_to is None or cutoff < rev.valid_to)
                   and all(getattr(rev.scope, field) in (None, getattr(scope, field))
                           for field in ("service", "environment", "resource"))),
                  key=lambda rev: (sum(getattr(rev.scope, field) is not None
                                       for field in ("service", "environment", "resource")),
                                   rev.valid_from, rev.known_at, rev.id), reverse=True)


def change_description(key, old, new):
    return f"{key}: {old} → {new}"


def reconsider(view, store, actor, changed, cutoff):
    for alternative in view.alternatives.values():
        source = view.documents[alternative.citation.document_id]
        if source.project != changed.project or (actor.organization_id != LEGACY and source.owner_user_id != actor.name):
            continue
        policy = revisions_for(view, alternative.blocker_key, alternative.scope, cutoff)
        budget = revisions_for(view, BUDGET, alternative.scope, cutoff) if alternative.estimated_cost is not None else []
        latest = [*policy[:1], *budget[:1]]
        evidence = [alternative.citation, *(r.evidence for r in latest)]
        if changed.id != source.id and not any(r.evidence.document_id == changed.id for r in latest):
            continue
        if len({c.document_id for c in evidence}) < 2 and actor.organization_id != LEGACY:
            continue
        changed_values = [change_description(r.key, previous.value if previous else
                          alternative.blocker_value if r.key == alternative.blocker_key else "unknown", r.value)
                          for r, previous in [(seq[0], seq[1] if len(seq) > 1 else None)
                                              for seq in (policy, budget) if seq]]
        activation = (alternative.id, tuple((r.key, r.value) for r in latest))
        # Suppress a re-upload of the same effective facts, including equivalent evidence.
        if changed.id != source.id and any(len(seq) > 1 and seq[0].value == seq[1].value
                                            and seq[0].evidence.document_id == changed.id for seq in (policy, budget)):
            continue
        recipient = source.team
        yield save_alert(
            store, actor, "BUTTERFLY", activation, title="A rejected decision depends on revised premises",
            detail="Review the revised premise against the documented decision.", citations=evidence,
            affected_ids=[alternative.id], premise_changes=changed_values,
            dependency_paths=[[r.key, source.title] for r in latest], target_department=recipient,
            recommendation="Check which original assumptions still hold.",
            trigger_document_id=changed.id, trigger_excerpt=changed.content[:450],
        )
        policy_resolved = policy and type(policy[0].value) is bool and policy[0].value != alternative.blocker_value
        budget_resolved = alternative.estimated_cost is None or (budget and alternative.estimated_cost <= budget[0].value)
        if policy_resolved and budget_resolved:
            yield save_alert(
                store, actor, "REWIND", activation, title=f"Reconsider: {alternative.title}",
                detail="The recorded policy blocker has changed and any documented cost fits the current budget.",
                citations=evidence, affected_ids=[alternative.id], premise_changes=changed_values,
                applicability=["Remaining implementation, capacity, and approval prerequisites are unverified."],
                recommendation="Reopen the decision and verify feasibility with the original stakeholders.",
                target_department=recipient,
                trigger_document_id=changed.id, trigger_excerpt=changed.content[:450],
            )


def dependency_graph(view):
    nodes = {doc.id: doc for doc in view.documents.values()
             if doc.doc_type in {"decision", "proposal", "dependency", "postmortem", "experience"}}
    references = {}
    for doc in nodes.values():
        references.setdefault((doc.project.casefold(), doc.title.casefold()), []).append(doc.id)
    outgoing = {}
    for doc in nodes.values():
        for match in islice(DEPENDENCY.finditer(doc.content), 12):
            reference = match[1].strip()
            if reference in PREMISE_REGISTRY:
                upstream = reference
            else:
                project, sep, title = reference.partition(" / ")
                candidates = references.get(((project if sep else doc.project).casefold(),
                                             (title if sep else reference).casefold()), [])
                if len(candidates) != 1:
                    continue
                upstream = candidates[0]
            citation = verified_citation(doc, match[0].strip())
            outgoing.setdefault(upstream, []).append((doc.id, citation))
    for edge in view.dependencies:
        if edge.target_kind != "alternative" and edge.target_id in nodes:
            outgoing.setdefault(edge.source_key, []).append((edge.target_id, edge.citation))
    return nodes, outgoing


def dependency_briefs(view, store, actor, changed, cutoff):
    nodes, outgoing = dependency_graph(view)
    for rev in view.premises:
        if rev.evidence.document_id != changed.id:
            continue
        frontier = deque()
        for target, citation in outgoing.get(rev.key, []):
            current = revisions_for(view, rev.key, scope_for(nodes[target]), cutoff)
            if len(current) > 1 and current[0].id == rev.id and current[1].value != rev.value:
                frontier.append((target, [rev.key], [citation, rev.evidence, current[1].evidence],
                                 change_description(rev.key, current[1].value, rev.value)))
        visited = set()
        while frontier and len(visited) < 40:
            target, path, evidence, change = frontier.popleft()
            if target in visited:
                continue
            visited.add(target)
            doc = nodes[target]
            direct = len(path) == 1
            path = [*path, doc.title]
            if actor.organization_id == LEGACY or doc.owner_user_id == actor.name:
                yield save_alert(
                    store, actor, "BUTTERFLY", (rev.id, target),
                    title=f"Review decision dependencies: {doc.title}",
                    detail=("A premise cited directly by this record changed."
                            if direct else "A documented upstream dependency changed. Review potential downstream impact."),
                    citations=evidence, affected_ids=[target], premise_changes=[change], dependency_paths=[path],
                    applicability=["Direct premise revision" if direct else "Potential downstream impact"],
                    recommendation="Verify whether the decision still holds under the current conditions.",
                    target_department=doc.team,
                    trigger_document_id=changed.id, trigger_excerpt=rev.evidence.quote,
                )
            if len(path) < 5:
                frontier.extend((next_id, path, [*evidence, edge], change)
                                for next_id, edge in outgoing.get(target, []) if next_id not in visited)


def route_revision_impacts(store, changed, uploader):
    """Run both decision mechanisms with a bounded alert budget per recipient."""
    cutoff = now_utc()
    actors = {(uploader.name, uploader.department_id): uploader}
    if uploader.organization_id != LEGACY:
        for doc in store.documents.values():
            if doc.organization_id == uploader.organization_id and doc.owner_user_id:
                actors.setdefault((doc.owner_user_id, doc.department_id), Identity(
                    doc.owner_user_id, frozenset({"member"}), doc.organization_id, doc.department_id))
    for actor in actors.values():
        view = authorized_view(store, actor, cutoff)
        if changed.id not in view.documents:
            continue
        for generator in (reconsider, dependency_briefs):
            list(islice(generator(view, store, actor, changed, cutoff), 4))
