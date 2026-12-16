"""! @brief Support optional Pydantic schema generation on Python 3.11."""

try:
    from typing_extensions import TypedDict
except ImportError:
    from typing import TypedDict
__all__ = ["TypedDict"]
