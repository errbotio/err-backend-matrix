import logging

from errbot.backends.base import Person, RoomOccupant

log = logging.getLogger(__name__)


class MatrixPerson(Person):
    """This class describes a person on the Matrix network."""

    def __init__(self, userid: str, displayname: str = None):
        if not userid.startswith("@") or ":" not in userid:
            log.warning(f"Matrix user ID format might be invalid: {userid}")

        self._userid = userid
        self._displayname = displayname

    @property
    def userid(self) -> str:
        return self._userid

    @property
    def username(self) -> str:
        if self._displayname:
            return self._displayname
        if self._userid.startswith("@") and ":" in self._userid:
            return self._userid[1:].split(":")[0]
        return self._userid

    @property
    def fullname(self) -> str:
        return self._displayname or self.username

    @property
    def aclattr(self) -> str:
        return self._userid

    # Errbot Person expectations
    person = aclattr
    nick = username
    client = userid

    def __str__(self) -> str:
        return self._userid

    def __unicode__(self) -> str:
        return self._userid

    def __eq__(self, other) -> bool:
        if not isinstance(other, MatrixPerson) or isinstance(other, MatrixRoomOccupant):
            return False
        return self._userid == other._userid

    def __hash__(self) -> int:
        return hash(self._userid)


class MatrixRoomOccupant(MatrixPerson, RoomOccupant):
    """This class represents a person inside a Matrix Room."""

    def __init__(self, userid: str, room, displayname: str = None):
        super().__init__(userid, displayname=displayname)
        self._room = room

    @property
    def room(self):
        return self._room

    def __str__(self) -> str:
        return f"{self._room}/{self._userid}"

    def __unicode__(self) -> str:
        return f"{self._room}/{self._userid}"

    def __eq__(self, other) -> bool:
        if not isinstance(other, MatrixRoomOccupant):
            return False
        return self.room == other.room and self.userid == other.userid

    def __hash__(self) -> int:
        return hash((self.userid, self.room))
