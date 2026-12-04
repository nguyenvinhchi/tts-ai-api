"""Release GPU/MPS memory after a model is dropped, so another model can be loaded in the same process."""

from __future__ import annotations

import gc


def release_device_memory() -> None:
    """Call after setting the model reference to None. Runs the garbage collector and empties the device cache."""
    gc.collect()
    try:
        import torch

        if torch.backends.mps.is_available():
            torch.mps.empty_cache()
        elif torch.cuda.is_available():
            torch.cuda.empty_cache()
    except ImportError:
        pass
