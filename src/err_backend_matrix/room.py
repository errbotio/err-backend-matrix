import logging
import weakref

from errbot.backends.base import Room, RoomError

log = logging.getLogger(__name__)

_active_backend_ref: weakref.ReferenceType | None = None


def set_active_backend(backend) -> None:
    """Register the active MatrixBackend weakly so unpickled rooms can re-attach."""
    global _active_backend_ref
    _active_backend_ref = weakref.ref(backend) if backend is not None else None


def get_active_backend():
    """Return the active MatrixBackend instance if still alive, else None."""
    return _active_backend_ref() if _active_backend_ref is not None else None


class MatrixRoom(Room):
    """This class represents a Multi-User Chatroom on Matrix."""

    def __init__(self, room_id_or_alias: str, backend=None):
        self._id_or_alias = room_id_or_alias
        self._backend = backend
        self._resolved_id = None

    def __getstate__(self) -> dict:
        if not self._id_or_alias.startswith("!") and self._backend is not None:
            self.resolve_room_id()
        state = self.__dict__.copy()
        state["_backend"] = None
        return state

    def __setstate__(self, state: dict) -> None:
        self.__dict__.update(state)
        self._backend = get_active_backend()
        if "_resolved_id" not in self.__dict__:
            self._resolved_id = None

    def __str__(self) -> str:
        return self._id_or_alias

    @property
    def id(self) -> str:
        return self._id_or_alias

    @property
    def aclattr(self) -> str:
        return self._id_or_alias

    @property
    def name(self) -> str:
        if self._backend is not None and self._backend.client is not None:
            resolved_id = self.resolve_room_id()
            room = self._backend.client.rooms.get(resolved_id)
            if room and room.name:
                return room.name
        return self._id_or_alias

    @property
    def exists(self) -> bool:
        if self._backend is not None and self._backend.client is not None:
            resolved_id = self.resolve_room_id()
            return resolved_id in self._backend.client.rooms
        return False

    @property
    def joined(self) -> bool:
        if self._backend is not None and self._backend.client is not None:
            resolved_id = self.resolve_room_id()
            return resolved_id in self._backend.client.rooms
        return False

    def join(self, username: str = None, password: str = None) -> None:
        if self._backend is None:
            raise RoomError("No backend associated with room")
        self._backend.run_async_coroutine_sync(self._backend.client.join(self._id_or_alias))

    def leave(self, reason: str = None) -> None:
        if self._backend is None:
            raise RoomError("No backend associated with room")
        room_id = self.resolve_room_id()
        if not room_id:
            raise RoomError("Could not resolve room ID to leave")
        self._backend.run_async_coroutine_sync(self._backend.client.room_leave(room_id))

    def create(self) -> None:
        if self._backend is None:
            raise RoomError("No backend associated with room")
        alias_localpart = None
        if self._id_or_alias.startswith("#") and ":" in self._id_or_alias:
            alias_localpart = self._id_or_alias[1:].split(":")[0]

        self._backend.run_async_coroutine_sync(
            self._backend.client.room_create(alias_localpart=alias_localpart, name=alias_localpart)
        )

    def destroy(self) -> None:
        if self._backend is None:
            raise RoomError("No backend associated with room")
        room_id = self.resolve_room_id()
        if room_id:
            self._backend.run_async_coroutine_sync(self._backend.client.room_leave(room_id))
            self._backend.run_async_coroutine_sync(self._backend.client.room_forget(room_id))

    @property
    def topic(self) -> str:
        if self._backend is not None and self._backend.client is not None:
            room = self._backend.client.rooms.get(self.resolve_room_id())
            if room:
                return room.topic or ""
        return ""

    @topic.setter
    def topic(self, topic: str) -> None:
        if self._backend is None:
            raise RoomError("No backend associated with room")
        room_id = self.resolve_room_id()
        if not room_id:
            raise RoomError("Could not resolve room ID to set topic")
        self._backend.run_async_coroutine_sync(
            self._backend.client.room_put_state(room_id=room_id, event_type="m.room.topic", content={"topic": topic})
        )

    @property
    def occupants(self) -> list:
        if self._backend is None or self._backend.client is None:
            return []
        room_id = self.resolve_room_id()
        if not room_id:
            return []
        room = self._backend.client.rooms.get(room_id)
        if not room:
            return []

        from .person import MatrixRoomOccupant

        return [MatrixRoomOccupant(user_id, self, displayname=user.name) for user_id, user in room.users.items()]

    def invite(self, *args) -> None:
        if self._backend is None:
            raise RoomError("No backend associated with room")
        room_id = self.resolve_room_id()
        if not room_id:
            raise RoomError("Could not resolve room ID to invite users")
        for user in args:
            user_id = user.userid if hasattr(user, "userid") else str(user)
            self._backend.run_async_coroutine_sync(self._backend.client.room_invite(room_id, user_id))

    def resolve_room_id(self) -> str:
        if self._id_or_alias.startswith("!"):
            return self._id_or_alias
        if self._resolved_id is not None:
            return self._resolved_id
        if self._backend is not None and self._backend.client is not None:
            # Check standard room list
            for room_id, room in self._backend.client.rooms.items():
                if room.canonical_alias == self._id_or_alias:
                    self._resolved_id = room_id
                    return room_id
            # Avoid deadlocking if called on the backend's active asyncio event-loop thread
            is_on_loop = getattr(self._backend, "is_on_event_loop_thread", None)
            if callable(is_on_loop) and is_on_loop():
                return self._id_or_alias
            # Fetch resolution via API
            try:
                res = self._backend.run_async_coroutine_sync(self._backend.client.room_resolve_alias(self._id_or_alias))
                # In matrix-nio, RoomResolveAliasResponse has room_id
                if res and isinstance(getattr(res, "room_id", None), str):
                    self._resolved_id = res.room_id
                    return res.room_id
            except Exception:
                log.debug(f"Failed to resolve room alias: {self._id_or_alias}", exc_info=True)
        return self._id_or_alias

    def __eq__(self, other) -> bool:
        if not isinstance(other, MatrixRoom):
            return False
        return self.resolve_room_id() == other.resolve_room_id()

    def __hash__(self) -> int:
        return hash(self.resolve_room_id())
