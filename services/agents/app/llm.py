from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class Message:
    role: str
    content: str


class LLMBackend(ABC):
    """One swappable interface for every local model the agents use."""

    @abstractmethod
    def generate(self, messages: Sequence[Message]) -> str:
        raise NotImplementedError


class NullLLM(LLMBackend):
    """Placeholder until a local model runtime is chosen in S6."""

    def generate(self, messages: Sequence[Message]) -> str:
        raise NotImplementedError("No local LLM backend is configured yet")
