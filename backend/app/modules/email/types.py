from dataclasses import dataclass


@dataclass
class TokenBundle:
    access_token: str
    refresh_token: str | None
    expires_in: int
