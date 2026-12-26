from concurrent.futures import ThreadPoolExecutor

from review_console.store import Store
from tests.conftest import fixture_names, load_fixture


def test_put_get_list_delete(tmp_path):
    store = Store(tmp_path / "db.sqlite")
    a = load_fixture("01-clean-jsonl.jsonl")
    b = load_fixture("03-first-error-jsonl.jsonl")
    store.put(a)
    store.put(b)
    assert store.count() == 2
    got = store.get(a.id)
    assert got is not None and got.to_dict() == a.to_dict()
    listed = store.list()
    assert {r["id"] for r in listed} == {a.id, b.id}
    row = next(r for r in listed if r["id"] == b.id)
    assert row["step_count"] == len(b.steps) and row["error_count"] == b.error_count
    assert row["duration_ms"] == b.ended_at - b.started_at
    # putting again replaces instead of duplicating
    a.name = "renamed"
    store.put(a)
    assert store.count() == 2 and store.get(a.id).name == "renamed"
    assert store.delete(a.id) is True
    assert store.delete(a.id) is False
    assert store.get(a.id) is None
    assert (
        store.conn.execute("SELECT COUNT(*) FROM steps WHERE run_id = ?", (a.id,)).fetchone()[0]
        == 0
    )
    store.close()


def test_store_persists_across_connections(tmp_path):
    path = tmp_path / "db.sqlite"
    s1 = Store(path)
    s1.put(load_fixture("01-clean-jsonl.jsonl"))
    s1.close()
    s2 = Store(path)
    assert s2.count() == 1
    s2.close()


def test_concurrent_reads_each_get_their_own_run(tmp_path):
    # The comparison page asks for two runs and their alignment at the same time.
    store = Store(tmp_path / "db.sqlite")
    ids = []
    for name in fixture_names():
        run = load_fixture(name)
        store.put(run)
        ids.append(run.id)
    wanted = ids * 300

    def read(run_id: str) -> str | None:
        run = store.get(run_id)
        return run.id if run else None

    with ThreadPoolExecutor(8) as pool:
        assert list(pool.map(read, wanted)) == wanted
    store.close()
