import app
from handlers import conversations
from session import new_farmer_id


def test_independent_browser_sessions_receive_different_opaque_identities():
    first = new_farmer_id()
    second = new_farmer_id()

    assert first != second
    assert first.startswith("frm_") and len(first) == 36
    assert second.startswith("frm_") and len(second) == 36


def test_gradio_initializes_identity_independently_when_each_session_loads():
    assert app.farmer_id.value is new_farmer_id


def test_new_chat_clears_thread_but_preserves_farmer_identity():
    farmer_id = new_farmer_id()
    retained_farmer_id, _, thread_id, turns, *_ = conversations.fresh_session(farmer_id)

    assert retained_farmer_id == farmer_id
    assert thread_id is None and turns == []
