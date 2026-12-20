"""Login policy.

The goal is to let attackers in (to observe them) while still looking like a real device: common
default credentials work at once, anything else works after a few attempts. Keep the policy fixed
during an experiment.
"""

WEAK_CREDENTIALS = frozenset(
    {
        "cisco:cisco",
        "admin:admin",
        "admin:cisco",
        "cisco:class",
        "admin:password",
        "netadmin:netadmin",
    }
)


class AuthPolicy:
    def __init__(self, accept_after_attempts: int) -> None:
        self._accept_after_attempts = accept_after_attempts

    def accept(self, username: str, password: str, attempt_number: int, is_trap_credential: bool) -> bool:
        if is_trap_credential:
            return True
        if f"{username}:{password}" in WEAK_CREDENTIALS:
            return True
        return attempt_number >= self._accept_after_attempts
