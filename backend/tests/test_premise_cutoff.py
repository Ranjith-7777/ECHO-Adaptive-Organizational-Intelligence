from datetime import datetime, timezone

from app.models import PremiseRevision, Scope
from app.store import MemoryStore


def day(value: int) -> datetime:
    return datetime(2026, 4, value, tzinfo=timezone.utc)


def test_backdated_correction_is_invisible_before_it_was_known():
    store = MemoryStore()
    project = Scope(project="Atlas")
    service = Scope(project="Atlas", service="checkout")
    old = store.add_revision(PremiseRevision(
        key="db.max_connections", value=100, scope=project, known_at=day(1), valid_from=day(1),
    ))
    new = store.add_revision(PremiseRevision(
        key=old.key, value=500, scope=project, known_at=day(10), valid_from=day(3),
    ))
    assert new.supersedes_id == old.id
    assert store.latest_revision(old.key, service, known_at=day(5), valid_at=day(5)) == old
    assert store.latest_revision(old.key, service, known_at=day(10), valid_at=day(2)) == old
    assert store.latest_revision(old.key, service, known_at=day(10), valid_at=day(5)) == new
    assert store.latest_revision(old.key, Scope(project="Orion"), known_at=day(10), valid_at=day(5)) is None
