"""The fake Cisco IOS router: modes, command parser, output templates, traps, consistency checker."""

from .consistency import Violation, check_consistency
from .device import ExecResult, IosDevice, PendingInput
from .persona import DEFAULT_PERSONA, Persona, default_persona
from .traps import Trap, TrapTokens, apply_traps, build_traps, random_trap_tokens

__all__ = [
    "DEFAULT_PERSONA",
    "ExecResult",
    "IosDevice",
    "PendingInput",
    "Persona",
    "Trap",
    "TrapTokens",
    "Violation",
    "apply_traps",
    "build_traps",
    "check_consistency",
    "default_persona",
    "random_trap_tokens",
]
