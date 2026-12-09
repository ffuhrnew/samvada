from samvada.store import Store


def msg(h, peer="p" * 32, direction="in", ts=1.0, content="hi"):
    return {"hash": h, "peer": peer, "direction": direction, "source": peer, "destination": "d" * 32,
            "content": content, "state": "delivered", "timestamp": ts}


def test_schema_version_and_reopen(tmp_path):
    s = Store(tmp_path / "x.db")
    assert s.schema_version == 1
    s.set_setting("a", {"b": 1}); s.close()
    assert Store(tmp_path / "x.db").get_setting("a") == {"b": 1}


def test_messages_conversations_unread(tmp_path):
    s = Store(tmp_path / "x.db")
    assert s.add_message(msg("1" * 64, ts=1)) and not s.add_message(msg("1" * 64, ts=1))  # duplicate ignored
    s.add_message(msg("2" * 64, ts=2, direction="out", content="yo"))
    s.add_message(msg("3" * 64, peer="q" * 32, ts=3))
    convs = s.conversations()
    assert [c["peer"] for c in convs] == ["q" * 32, "p" * 32]
    assert convs[1]["unread"] == 1 and convs[1]["last_content"] == "yo"
    s.mark_read("p" * 32)
    assert s.conversations()[1]["unread"] == 0
    assert [m["content"] for m in s.messages("p" * 32)] == ["hi", "yo"]
    assert s.delete_conversation("p" * 32) == 2


def test_state_update_and_unfinished_outbound(tmp_path):
    s = Store(tmp_path / "x.db")
    m = msg("4" * 64, direction="out"); m["state"] = "sending"
    s.add_message(m)
    assert s.fail_unfinished_outbound() == 1
    assert s.get_message("4" * 64)["state"] == "failed"
    assert s.set_message_state("4" * 64, "delivered")


def test_announces_and_names(tmp_path):
    s = Store(tmp_path / "x.db")
    s.upsert_announce("a" * 32, "lxmf.delivery", "i" * 32, "Alice", 2)
    s.upsert_announce("a" * 32, "lxmf.delivery", "i" * 32, None, 1)  # keeps the known name
    assert s.name_for("a" * 32) == "Alice"
    s.put_contact("a" * 32, "My Alice", True)
    assert s.name_for("a" * 32) == "My Alice"  # own name wins
    assert [a["display_name"] for a in s.announces(q="ali")] == ["Alice"]
    assert s.announces(aspect="nomadnetwork.node") == []
    assert s.contacts()[0]["favourite"] == 1 and s.delete_contact("a" * 32)


def test_plugin_kv_is_per_plugin(tmp_path):
    s = Store(tmp_path / "x.db")
    s.kv_set("p1", "k", [1]); s.kv_set("p2", "k", [2])
    assert s.kv_get("p1", "k") == [1] and s.kv_get("p2", "k") == [2] and s.kv_get("p1", "none", 9) == 9
    assert s.kv_keys("p1") == ["k"]
