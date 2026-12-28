import pytest

from adaptive_memory.memory.store import SQLiteStore, norm_hash
from adaptive_memory.memory.vector import LanceIndex


def test_add_and_list(tmp_path):
    s = SQLiteStore(tmp_path / "m.sqlite")
    r = s.add("u", "User likes tea", session_id="s1", turn_idx=0, excerpt="I like tea")
    s.commit()
    assert r.status == "active" and r.version == 1 and r.lineage_id == r.id
    assert [x.id for x in s.list("u")] == [r.id]
    assert s.list("other") == []


def test_normalized_hash_ignores_case_and_punctuation():
    assert norm_hash("User lives in Porto.") == norm_hash("  user LIVES in porto ")
    assert norm_hash("User lives in Porto") != norm_hash("User lives in Lyon")


def test_supersede_versioning(tmp_path):
    s = SQLiteStore(tmp_path / "m.sqlite")
    a = s.add("u", "User lives in Lyon"); s.commit()
    b = s.supersede(a, "User lives in Paris"); s.commit()
    a2 = s.get(a.id)
    assert a2.status == "superseded" and a2.superseded_by == b.id
    assert b.version == 2 and b.supersedes == a.id and b.lineage_id == a.lineage_id
    assert [x.text for x in s.list("u")] == ["User lives in Paris"]
    with pytest.raises(ValueError):
        s.supersede(a2, "again")


def test_delete_tombstone_and_purge(tmp_path):
    s = SQLiteStore(tmp_path / "m.sqlite")
    a = s.add("u", "User address is 1 Main St"); s.commit()
    s.log("u", "ADD", a.id, new_text=a.text)
    s.delete(a, "forget", purge=False); s.commit()
    assert s.get(a.id).status == "deleted" and s.get(a.id).text == "User address is 1 Main St"
    assert s.list("u") == []
    b = s.add("u", "User phone is 555"); s.commit()
    b2 = s.supersede(b, "User phone is 777"); s.commit()
    s.log("u", "UPDATE", b2.id, old_text=b.text, new_text=b2.text)
    s.delete(b2, "forget", purge=True); s.commit()
    assert s.get(b.id).text == "[purged]" and s.get(b2.id).text == "[purged]"
    assert all("777" not in (h["new_text"] or "") for h in s.history("u"))
    with pytest.raises(ValueError):
        s.delete(s.get(b2.id), "again")


def test_persistence_across_reopen(tmp_path):
    s = SQLiteStore(tmp_path / "m.sqlite")
    a = s.add("u", "User has a dog"); s.commit(); s.close()
    s2 = SQLiteStore(tmp_path / "m.sqlite")
    assert s2.get(a.id).text == "User has a dog"


def test_lance_index_user_isolation_and_remove(tmp_path):
    ix = LanceIndex(tmp_path / "lance", 4)
    ix.upsert("a", "u1", [1, 0, 0, 0]); ix.upsert("b", "u2", [1, 0, 0, 0]); ix.upsert("c", "u1", [0, 1, 0, 0])
    res = ix.search("u1", [1, 0, 0, 0], 5)
    assert [r[0] for r in res][0] == "a" and "b" not in [r[0] for r in res]
    assert abs(res[0][1] - 1.0) < 1e-5
    ix.remove("a")
    assert ix.ids("u1") == {"c"}
    with pytest.raises(ValueError):
        ix.upsert("x", "u1", [1, 0])
