"""LangChain document loader for AgenticSystemCore knowledge nodes."""

from .loader import AGSCLoader, DigestMismatchError

__all__ = ["AGSCLoader", "DigestMismatchError"]
__version__ = "0.1.0"
