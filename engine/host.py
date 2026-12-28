"""Optional server-side host for an app that does not already have an agent loop."""

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True, slots=True)
class FinalTurn:
    account: str
    bot_id: str
    call_id: str
    turn: int
    language: str
    text: str


class VoiceHost(Protocol):
    def allows(self, account: str, bot_id: str) -> bool:
        """Fast local ACL check. The host must also enforce access at the data source."""
        ...

    async def read(self, request: FinalTurn) -> str:
        """Return a short spoken answer. No writes or delegated approvals."""
        ...
