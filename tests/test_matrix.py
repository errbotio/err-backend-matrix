import asyncio
import importlib
import importlib.metadata
import pickle
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest
from errbot.backend_plugin_manager import BackendPluginManager
from errbot.backends.base import ONLINE, Message
from errbot.bootstrap import CORE_BACKENDS
from errbot.core import ErrBot
from errbot.storage.shelf import ShelfStoragePlugin
from errbot.utils import entry_point_plugins, find_roots
from nio import InviteMemberEvent, RoomCreateResponse, RoomMemberEvent, RoomMessageText, RoomSendResponse

from err_backend_matrix.matrix import MatrixBackend
from err_backend_matrix.person import MatrixPerson, MatrixRoomOccupant
from err_backend_matrix.room import MatrixRoom, set_active_backend


# Mock Errbot Config class for initialization
class MockConfig:
    def __init__(self):
        self.__dict__.update(importlib.import_module("errbot.config-template").__dict__)
        self.BOT_LOG_LEVEL = 10
        self.BOT_ADMINS = ["@admin:matrix.org"]
        self.BOT_IDENTITY = {
            "homeserver": "https://matrix.org",
            "username": "@bot:matrix.org",
            "password": "botpassword",
            "auto_join_on_invite": True,
        }
        self.CHATROOM_PRESENCE = []
        self.BOT_PREFIX = "!"
        self.BOT_ASYNC = False
        self.BOT_ASYNC_POOLSIZE = 10
        self.BOT_ALT_PREFIX_CASEINSENSITIVE = True
        self.BOT_ALT_PREFIXES = []
        self.MESSAGE_SIZE_LIMIT = 10000
        self.DIVERT_TO_PRIVATE = ()
        self.DIVERT_TO_THREAD = ()


# Define standard fixtures
@pytest.fixture
def mock_config():
    return MockConfig()


@pytest.fixture
def backend(mock_config):
    backend = MatrixBackend(mock_config)
    backend.client = MagicMock()
    backend.client.user_id = "@bot:matrix.org"
    backend.bot_identifier = MatrixPerson("@bot:matrix.org")
    backend.loop = MagicMock()
    return backend


def test_person_properties():
    # Test standard MatrixPerson
    person = MatrixPerson("@alice:matrix.org")
    assert person.userid == "@alice:matrix.org"
    assert person.username == "alice"
    assert person.fullname == "alice"
    assert person.nick == "alice"
    assert person.person == "@alice:matrix.org"
    assert person.client == "@alice:matrix.org"
    assert str(person) == "@alice:matrix.org"

    # Test with custom display name
    person_with_display = MatrixPerson("@alice:matrix.org", displayname="Alice Smith")
    assert person_with_display.username == "Alice Smith"
    assert person_with_display.fullname == "Alice Smith"
    assert person_with_display.nick == "Alice Smith"

    # Test equality and hashing
    person2 = MatrixPerson("@alice:matrix.org")
    assert person == person2
    assert hash(person) == hash(person2)


def test_room_occupant_properties():
    room = MatrixRoom("!room:matrix.org")
    occupant = MatrixRoomOccupant("@bob:matrix.org", room, displayname="Bob")

    assert occupant.room == room
    assert occupant.userid == "@bob:matrix.org"
    assert occupant.username == "Bob"
    assert str(occupant) == "!room:matrix.org/@bob:matrix.org"

    occupant2 = MatrixRoomOccupant("@bob:matrix.org", room, displayname="Bob")
    assert occupant == occupant2
    assert hash(occupant) == hash(occupant2)


def test_room_methods_and_resolution(backend):
    room = MatrixRoom("!room:matrix.org", backend)

    # Setup mocked client functions
    backend.client.rooms = {}
    backend.run_async_coroutine_sync = MagicMock()

    # Test joined and exists checks
    assert not room.exists
    assert not room.joined

    # Mock joined room
    mock_nio_room = MagicMock()
    mock_nio_room.name = "My Room"
    mock_nio_room.topic = "My Topic"
    mock_nio_room.canonical_alias = "#myroom:matrix.org"
    backend.client.rooms = {"!room:matrix.org": mock_nio_room}

    assert room.exists
    assert room.joined
    assert room.name == "My Room"
    assert room.topic == "My Topic"

    # Test Join/Leave
    room.join()
    backend.run_async_coroutine_sync.assert_called_with(backend.client.join("!room:matrix.org"))

    room.leave()
    backend.run_async_coroutine_sync.assert_called_with(backend.client.room_leave("!room:matrix.org"))

    # Test invite
    room.invite("@invited:matrix.org")
    backend.run_async_coroutine_sync.assert_called_with(
        backend.client.room_invite("!room:matrix.org", "@invited:matrix.org")
    )


def test_backend_build_identifier(backend):
    # Room ID
    ident = backend.build_identifier("!roomid:matrix.org")
    assert isinstance(ident, MatrixRoom)
    assert ident.id == "!roomid:matrix.org"

    # Room Alias
    ident_alias = backend.build_identifier("#alias:matrix.org")
    assert isinstance(ident_alias, MatrixRoom)
    assert ident_alias.id == "#alias:matrix.org"

    # Person MXID
    ident_person = backend.build_identifier("@user:matrix.org")
    assert isinstance(ident_person, MatrixPerson)
    assert not isinstance(ident_person, MatrixRoomOccupant)
    assert ident_person.userid == "@user:matrix.org"

    # Room Occupant (room ID)
    ident_occ = backend.build_identifier("!roomid:matrix.org/@user:matrix.org")
    assert isinstance(ident_occ, MatrixRoomOccupant)
    assert ident_occ.userid == "@user:matrix.org"
    assert isinstance(ident_occ.room, MatrixRoom)
    assert ident_occ.room.id == "!roomid:matrix.org"

    # Room Occupant (room alias)
    ident_alias_occ = backend.build_identifier("#alias:matrix.org/@user:matrix.org")
    assert isinstance(ident_alias_occ, MatrixRoomOccupant)
    assert ident_alias_occ.userid == "@user:matrix.org"
    assert isinstance(ident_alias_occ.room, MatrixRoom)
    assert ident_alias_occ.room.id == "#alias:matrix.org"

    # Room ID / alias containing '/' without '/@' remains a MatrixRoom
    ident_slash_room = backend.build_identifier("!abc/def:matrix.org")
    assert isinstance(ident_slash_room, MatrixRoom)
    assert ident_slash_room.id == "!abc/def:matrix.org"

    ident_slash_occ = backend.build_identifier("!abc/def:matrix.org/@user:matrix.org")
    assert isinstance(ident_slash_occ, MatrixRoomOccupant)
    assert ident_slash_occ.room.id == "!abc/def:matrix.org"
    assert ident_slash_occ.userid == "@user:matrix.org"

    # Trailing '/@' with empty user part must not produce a bogus '@' occupant
    ident_trailing_at = backend.build_identifier("!abc:matrix.org/@")
    assert isinstance(ident_trailing_at, MatrixRoom)
    assert ident_trailing_at.id == "!abc:matrix.org/@"

    # Surrounding whitespace is stripped
    ident_trimmed = backend.build_identifier("  !roomid:matrix.org/@user:matrix.org  ")
    assert isinstance(ident_trimmed, MatrixRoomOccupant)
    assert ident_trimmed.userid == "@user:matrix.org"
    assert ident_trimmed.room.id == "!roomid:matrix.org"


def test_identifier_equality_and_round_trips(backend):
    mock_nio_room = MagicMock()
    mock_nio_room.canonical_alias = "#general:matrix.org"
    backend.client.rooms = {"!room:matrix.org": mock_nio_room}

    person = MatrixPerson("@alice:matrix.org", displayname="Alice")
    room = MatrixRoom("!room:matrix.org", backend)
    alias_room = MatrixRoom("#general:matrix.org", backend)
    occupant = MatrixRoomOccupant("@alice:matrix.org", room, displayname="Alice")
    alias_occupant = MatrixRoomOccupant("@alice:matrix.org", alias_room, displayname="Alice")

    # build_identifier(str(id)) == id
    for ident in (person, room, alias_room, occupant, alias_occupant):
        rebuilt = backend.build_identifier(str(ident))
        assert type(rebuilt) is type(ident)
        assert rebuilt == ident
        assert ident == rebuilt
        assert hash(rebuilt) == hash(ident)

    # query_room(str(room)) == room
    for room_ident in (room, alias_room):
        queried = backend.query_room(str(room_ident))
        assert isinstance(queried, MatrixRoom)
        assert queried == room_ident
        assert room_ident == queried
        assert hash(queried) == hash(room_ident)

    # Resolved alias room equals canonical room ID
    assert alias_room == room
    assert alias_occupant == occupant

    # Cross-type equality must be symmetric and False
    assert person != occupant
    assert occupant != person
    assert person != room
    assert room != person
    assert occupant != room
    assert room != occupant


@pytest.mark.parametrize("protocol", [2, pickle.HIGHEST_PROTOCOL])
def test_identifier_pickle_round_trips(backend, protocol):
    mock_nio_room = MagicMock()
    mock_nio_room.canonical_alias = "#general:matrix.org"
    mock_nio_room.name = "General"
    mock_nio_room.topic = "Welcome"
    backend.client.rooms = {"!room:matrix.org": mock_nio_room}

    person = MatrixPerson("@alice:matrix.org", displayname="Alice")
    room = MatrixRoom("!room:matrix.org", backend)
    alias_room = MatrixRoom("#general:matrix.org", backend)
    occupant = MatrixRoomOccupant("@alice:matrix.org", room, displayname="Alice")
    alias_occupant = MatrixRoomOccupant("@alice:matrix.org", alias_room, displayname="Alice")

    for ident in (person, room, alias_room, occupant, alias_occupant):
        unpickled = pickle.loads(pickle.dumps(ident, protocol=protocol))
        assert type(unpickled) is type(ident)
        assert unpickled == ident
        assert ident == unpickled
        assert hash(unpickled) == hash(ident)
        assert str(unpickled) == str(ident)

    # Re-attaches to active backend so Room methods keep working after unpickling
    unpickled_room = pickle.loads(pickle.dumps(room, protocol=protocol))
    assert unpickled_room._backend is backend
    assert unpickled_room.exists is True
    assert unpickled_room.joined is True
    assert unpickled_room.name == "General"
    assert unpickled_room.topic == "Welcome"

    unpickled_occupant = pickle.loads(pickle.dumps(occupant, protocol=protocol))
    assert unpickled_occupant._room._backend is backend
    assert unpickled_occupant.fullname == "Alice"

    # Standalone unpickling (no active backend) safely leaves _backend as None
    raw_room = pickle.dumps(room, protocol=protocol)
    set_active_backend(None)
    try:
        detached_room = pickle.loads(raw_room)
        assert detached_room._backend is None
        assert detached_room == room
    finally:
        set_active_backend(backend)


def test_alias_room_pickled_before_join_resolves_after_join(backend):
    backend.loop = None
    backend.client.rooms = {}
    backend.client.room_resolve_alias = AsyncMock(return_value=None)
    pre_join = MatrixRoom("#general:matrix.org", backend)
    unpickled = pickle.loads(pickle.dumps(pre_join))

    mock_nio_room = MagicMock()
    mock_nio_room.canonical_alias = "#general:matrix.org"
    backend.client.rooms = {"!room:matrix.org": mock_nio_room}

    live_room = MatrixRoom("!room:matrix.org", backend)
    assert unpickled == live_room
    assert live_room == unpickled
    assert hash(unpickled) == hash(live_room)


@pytest.mark.asyncio
async def test_pickle_unjoined_alias_on_event_loop_thread_does_not_deadlock(backend):
    backend.loop = asyncio.get_running_loop()
    backend.client.rooms = {}
    backend.client.room_resolve_alias = AsyncMock(return_value=MagicMock(room_id="!resolved:matrix.org"))

    room = MatrixRoom("#unjoined:matrix.org", backend)
    raw = pickle.dumps(room)
    unpickled = pickle.loads(raw)
    assert str(unpickled) == "#unjoined:matrix.org"
    backend.client.room_resolve_alias.assert_not_called()

    async def noop():
        return 1

    with pytest.raises(RuntimeError, match="Cannot block synchronously"):
        backend.run_async_coroutine_sync(noop())


def test_identifier_shelf_storage_round_trips(backend, mock_config, tmp_path):
    mock_config.BOT_DATA_DIR = str(tmp_path)
    storage_plugin = ShelfStoragePlugin(mock_config)
    shelf = storage_plugin.open("test_identifiers")

    mock_nio_room = MagicMock()
    mock_nio_room.canonical_alias = "#general:matrix.org"
    backend.client.rooms = {"!room:matrix.org": mock_nio_room}

    identifiers = {
        "person": MatrixPerson("@alice:matrix.org", displayname="Alice"),
        "room": MatrixRoom("!room:matrix.org", backend),
        "alias_room": MatrixRoom("#general:matrix.org", backend),
        "occupant": MatrixRoomOccupant(
            "@alice:matrix.org", MatrixRoom("!room:matrix.org", backend), displayname="Alice"
        ),
        "alias_occupant": MatrixRoomOccupant(
            "@alice:matrix.org", MatrixRoom("#general:matrix.org", backend), displayname="Alice"
        ),
    }

    try:
        for key, ident in identifiers.items():
            shelf.set(key, ident)
            loaded = shelf.get(key)
            assert loaded == ident
            assert ident == loaded
            assert str(loaded) == str(ident)
    finally:
        shelf.close()


def test_on_room_message(backend):
    # Mock message callback
    backend.callback_message = MagicMock()
    backend.callback_mention = MagicMock()

    # Create mock room and event
    mock_room = MagicMock()
    mock_room.room_id = "!room:matrix.org"
    mock_room.canonical_alias = None
    mock_room.users = {
        "@alice:matrix.org": MagicMock(name="Alice"),
        "@bot:matrix.org": MagicMock(name="Bot"),
        "@charlie:matrix.org": MagicMock(name="Charlie"),
    }

    event = MagicMock(spec=RoomMessageText)
    event.sender = "@alice:matrix.org"
    event.body = "Hello @bot:matrix.org check this out!"
    event.event_id = "$eventid123"

    # Call handler
    backend.on_room_message(mock_room, event)

    # Verify callback_message was triggered
    backend.callback_message.assert_called_once()
    msg = backend.callback_message.call_args[0][0]
    assert isinstance(msg, Message)
    assert msg.body == "Hello @bot:matrix.org check this out!"
    assert msg.extras["event_id"] == "$eventid123"
    assert isinstance(msg.frm, MatrixRoomOccupant)
    assert msg.frm.userid == "@alice:matrix.org"
    assert isinstance(msg.to, MatrixRoom)
    assert msg.to.id == "!room:matrix.org"

    # Verify callback_mention was triggered
    backend.callback_mention.assert_called_once()
    mentioned_list = backend.callback_mention.call_args[0][1]
    assert len(mentioned_list) == 1
    assert mentioned_list[0].userid == "@bot:matrix.org"


def test_on_room_member(backend):
    backend.callback_room_joined = MagicMock()
    backend.callback_room_left = MagicMock()
    backend.callback_presence = MagicMock()

    mock_room = MagicMock()
    mock_room.room_id = "!room:matrix.org"

    # 1. Bot joined room
    event_bot_join = MagicMock(spec=RoomMemberEvent)
    event_bot_join.state_key = "@bot:matrix.org"
    event_bot_join.membership = "join"
    backend.on_room_member(mock_room, event_bot_join)
    backend.callback_room_joined.assert_called_once()

    # 2. Bot left room
    event_bot_leave = MagicMock(spec=RoomMemberEvent)
    event_bot_leave.state_key = "@bot:matrix.org"
    event_bot_leave.membership = "leave"
    backend.on_room_member(mock_room, event_bot_leave)
    backend.callback_room_left.assert_called_once()

    # 3. Other user joined (maps to presence ONLINE)
    event_user_join = MagicMock(spec=RoomMemberEvent)
    event_user_join.state_key = "@user:matrix.org"
    event_user_join.membership = "join"
    backend.on_room_member(mock_room, event_user_join)
    backend.callback_presence.assert_called_once()
    presence = backend.callback_presence.call_args[0][0]
    assert presence.status == ONLINE
    assert presence.identifier.userid == "@user:matrix.org"


def test_on_invite(backend):
    backend.run_async_coroutine = MagicMock()
    mock_room = MagicMock()
    mock_room.room_id = "!room:matrix.org"

    event = MagicMock(spec=InviteMemberEvent)
    event.sender = "@alice:matrix.org"

    backend.on_invite(mock_room, event)
    backend.run_async_coroutine.assert_called_once_with(backend.client.join("!room:matrix.org"))


@pytest.mark.asyncio
async def test_async_send_message_room(backend):
    # Setup client mocks
    backend.client.room_send = AsyncMock(return_value=RoomSendResponse("$send_event_id", "!room:matrix.org"))
    backend.client.room_resolve_alias = AsyncMock()

    # Create room message
    room_obj = MatrixRoom("!room:matrix.org", backend)
    msg = Message("Hello group!", to=room_obj)
    msg.parent = Message("Parent message")
    msg.parent.extras["event_id"] = "$parent_event_id"

    # Send
    await backend._async_send_message(msg)

    # Check that room_send was called with the correct parameters
    backend.client.room_send.assert_called_once()
    call_args = backend.client.room_send.call_args[1]
    assert call_args["room_id"] == "!room:matrix.org"
    assert call_args["message_type"] == "m.room.message"
    assert call_args["content"]["body"] == "Hello group!"
    assert call_args["content"]["m.relates_to"]["m.in_reply_to"]["event_id"] == "$parent_event_id"
    assert msg.extras["event_id"] == "$send_event_id"


@pytest.mark.asyncio
async def test_async_send_message_direct(backend):
    # Mock room_create and room_send
    backend.client.rooms = {}
    backend.client.room_create = AsyncMock(return_value=RoomCreateResponse("!new_dm_room:matrix.org"))
    backend.client.room_send = AsyncMock(return_value=RoomSendResponse("$event_id", "!new_dm_room:matrix.org"))

    # Direct message
    person = MatrixPerson("@alice:matrix.org")
    msg = Message("Hello Alice!", to=person)

    await backend._async_send_message(msg)

    # Check room creation and sending
    backend.client.room_create.assert_called_once()
    backend.client.room_send.assert_called_once()
    assert backend.client.room_send.call_args[1]["room_id"] == "!new_dm_room:matrix.org"


def test_entry_point_metadata():
    eps = importlib.metadata.entry_points(group="errbot.backend_plugins")
    matrix_eps = [ep for ep in eps if ep.name == "matrix"]
    assert len(matrix_eps) == 1
    assert matrix_eps[0].value == "err_backend_matrix:MatrixBackend"
    assert matrix_eps[0].load() is MatrixBackend


def test_entry_point_plugins_discovery():
    paths = entry_point_plugins("errbot.backend_plugins")
    assert any((Path(p) / "err_backend_matrix.plug").is_file() for p in paths)


def test_find_roots_discovery():
    repo_root = Path(__file__).resolve().parent.parent
    roots = find_roots(str(repo_root))
    expected_dir = (repo_root / "src" / "err_backend_matrix").resolve()
    assert any(Path(r).resolve() == expected_dir for r in roots)


def test_backend_plugin_manager_discovery(mock_config):
    bpm = BackendPluginManager(mock_config, "errbot.backends", "Matrix", ErrBot, CORE_BACKENDS)
    assert bpm.plugin_info is not None
    assert bpm.plugin_info.name == "Matrix"
    assert bpm.plugin_info.module == "matrix"

    loaded = bpm.load_plugin()
    assert isinstance(loaded, ErrBot)
    assert type(loaded).__name__ == "MatrixBackend"
    assert loaded.mode == "matrix"
