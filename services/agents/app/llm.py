from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class Message:
    role: str
    content: str


class LLMBackend(ABC):
    """Interface for the LLM backend used by agents."""

    @abstractmethod
    def generate(self, messages: Sequence[Message]) -> str:
        raise NotImplementedError
