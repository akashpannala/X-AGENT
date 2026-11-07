"""Reviewer backends for the shift-left check.

The real backend loads the frozen base model plus the S2 soft-prompt adapter and
scores a boolean vulnerability candidate. Reviewers only produce findings; they
never act on code.
"""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from .extractor import FunctionUnit
from .gate import Finding

SYSTEM_PROMPT = (
    "You are CyberGuardian, a Python application security reviewer. Analyze "
    "the supplied Python code. Return only a JSON object with keys "
    '"security_vulnerability" (boolean), "category" (string or null), '
    '"cwe" (string or null), and "evidence" (short explanation grounded in '
    "the supplied code). Do not invent vulnerabilities or claim certainty "
    "when the code does not support it."
)


class Reviewer(Protocol):
    def review(self, unit: FunctionUnit) -> Finding | None:
        ...


class NullReviewer:
    """Deterministic no-op reviewer for tests and CI smoke runs."""

    def review(self, unit: FunctionUnit) -> Finding | None:
        return None


class QwenSoftPromptReviewer:
    """Base model + PEFT soft-prompt adapter, frozen, CPU capable."""

    def __init__(
        self,
        base_dir: str | Path,
        adapter_dir: str | Path,
        max_length: int = 1024,
        num_threads: int = 4,
    ) -> None:
        self.base_dir = str(base_dir)
        self.adapter_dir = str(adapter_dir)
        self.max_length = max_length
        self.num_threads = num_threads
        self._model = None
        self._tokenizer = None

    def _load(self) -> None:
        if self._model is not None:
            return
        import torch
        from peft import PeftModel
        from transformers import AutoModelForCausalLM, AutoTokenizer

        for path in (self.base_dir, self.adapter_dir):
            if not Path(path).exists():
                raise FileNotFoundError(f"Model path not found: {path}")

        torch.set_num_threads(self.num_threads)
        self._tokenizer = AutoTokenizer.from_pretrained(
            self.base_dir, local_files_only=True, use_fast=True
        )
        base = AutoModelForCausalLM.from_pretrained(
            self.base_dir,
            dtype=torch.bfloat16,
            low_cpu_mem_usage=True,
            local_files_only=True,
        )
        model = PeftModel.from_pretrained(
            base, self.adapter_dir, is_trainable=False, local_files_only=True
        )
        model.eval()
        model.config.use_cache = False
        self._model = model
        self._torch = torch

    def _prompt_ids(self, unit: FunctionUnit) -> list[int]:
        assert self._tokenizer is not None
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": (
                    "Classify this Python code for security vulnerabilities.\n\n"
                    f"```python\n{unit.source}\n```"
                ),
            },
        ]
        text = self._tokenizer.apply_chat_template(
            messages, tokenize=False, add_generation_prompt=True
        )
        text += '{"security_vulnerability":'
        return self._tokenizer(text, add_special_tokens=False)["input_ids"]

    def _score(self, prefix_ids: list[int], value: str) -> float:
        tokenizer = self._tokenizer
        assert tokenizer is not None
        suffix_ids = tokenizer(" " + value, add_special_tokens=False)["input_ids"]
        allowed = self.max_length - len(suffix_ids)
        if allowed <= 0:
            raise ValueError("max_length is too small for the candidate suffix")
        prefix_ids = prefix_ids[-allowed:]
        input_ids = self._torch.tensor(
            [prefix_ids + suffix_ids], dtype=self._torch.long
        )
        attention_mask = self._torch.ones_like(input_ids)
        with self._torch.inference_mode():
            logits = self._model(input_ids=input_ids, attention_mask=attention_mask).logits
        position = len(prefix_ids) - 1
        log_probs = self._torch.log_softmax(logits[0, position, :].float(), dim=-1)
        targets = self._torch.tensor(suffix_ids, dtype=self._torch.long)
        return float(log_probs.gather(-1, targets).sum().item())

    def review(self, unit: FunctionUnit) -> Finding | None:
        self._load()
        prefix_ids = self._prompt_ids(unit)
        true_logprob = self._score(prefix_ids, "true")
        false_logprob = self._score(prefix_ids, "false")
        probabilities = self._torch.softmax(
            self._torch.tensor([false_logprob, true_logprob], dtype=self._torch.float64),
            dim=0,
        )
        confidence = float(probabilities[1].item())
        return Finding(
            file=unit.path,
            line=unit.lineno,
            function=unit.qualname,
            cwe=None,
            confidence=confidence,
            explanation=(
                "Soft-prompt model assigned vulnerability probability "
                f"{confidence:.4f} to this function."
            ),
            fix=None,
        )
