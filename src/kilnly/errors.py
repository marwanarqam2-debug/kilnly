"""Typed errors with stable codes.

Exit-code contract used by the CLI:
  0  the request was answered
  1  a negative answer about valid input (conflict, illegal transition,
     incompatibility, overpayment)
  2  unusable input or environment (bad format, missing actor, unknown
     reference)
"""


class KilnlyError(Exception):
    """Base error carrying a stable machine-readable code."""

    code = "kilnly_error"
    exit_code = 2

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class ValidationError(KilnlyError):
    code = "validation_error"
    exit_code = 2


class NotFoundError(KilnlyError):
    code = "not_found"
    exit_code = 2


class ConflictError(KilnlyError):
    code = "conflict"
    exit_code = 1


class TransitionError(KilnlyError):
    code = "illegal_transition"
    exit_code = 1


class CompatibilityError(KilnlyError):
    """A physically incompatible combination (cone, load, glaze...)."""

    code = "incompatible"
    exit_code = 1


def conflict_or_validation(exc: Exception, conflict_message: str) -> KilnlyError:
    """Map a SQLite integrity failure to the error it actually is.

    Only a UNIQUE constraint failure means "already exists" (a conflict,
    exit 1). A CHECK or FOREIGN KEY failure is unusable input (exit 2)
    and must not be reported as a duplicate that may not exist.
    """
    if "UNIQUE constraint failed" in str(exc):
        return ConflictError(conflict_message)
    return ValidationError(f"constraint violated: {exc}")
