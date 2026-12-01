"""Optional PyTorch CUDA FP16 runtime for the text detectors."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
from numpy.typing import NDArray

from .config import KoreanNerSettings, Settings

if TYPE_CHECKING:
    from transformers import PreTrainedModel, PreTrainedTokenizerBase


class CudaFp16Unavailable(RuntimeError):
    """The requested CUDA-only inference mode cannot be provided."""


@dataclass(frozen=True, slots=True)
class TorchCudaSession:
    model: PreTrainedModel
    tokenizer: PreTrainedTokenizerBase

    @classmethod
    def load(cls, settings: Settings | KoreanNerSettings) -> TorchCudaSession:
        """Load original model weights onto CUDA without importing ONNX Runtime."""
        import torch
        from transformers import AutoModelForTokenClassification, AutoTokenizer

        if settings.device != "cuda" or not torch.cuda.is_available():
            raise CudaFp16Unavailable("PyTorch FP16 requires OPF_DEVICE=cuda and CUDA")
        options = {"revision": settings.model_revision, "cache_dir": settings.hf_cache_dir}
        model = AutoModelForTokenClassification.from_pretrained(
            settings.model_id, **options, dtype=torch.float16, weights_only=True
        ).to("cuda").eval()
        tokenizer = AutoTokenizer.from_pretrained(settings.model_id, **options)
        return cls(model, tokenizer)

    def get_providers(self) -> list[str]:
        return ["PyTorch CUDA FP16"]

    def logits(self, inputs: dict[str, NDArray[np.int64]]) -> NDArray[np.float32]:
        """Return logits for the existing NumPy span decoder."""
        import torch

        tensors = {
            name: torch.as_tensor(inputs[name], device="cuda")
            for name in self.tokenizer.model_input_names
            if name in inputs
        }
        with torch.inference_mode():
            logits = self.model(**tensors).logits
            return logits.to(device="cpu", dtype=torch.float32).numpy()[0]


def opf_calibration_path(settings: Settings) -> Path:
    from huggingface_hub import hf_hub_download

    return Path(hf_hub_download(
        settings.model_id,
        "viterbi_calibration.json",
        revision=settings.model_revision,
        cache_dir=settings.hf_cache_dir,
    ))
