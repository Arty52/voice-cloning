"""Conditioning-vector interpolation; weights are not perceptual percentages."""
from contextlib import contextmanager
import math


def blend_vectors(a: list[float], b: list[float], weight_b: float) -> list[float]:
    if isinstance(weight_b, bool) or not math.isfinite(weight_b) or not 0 <= weight_b <= 1:
        raise ValueError("Voice B weight must be finite and between zero and one.")
    if not a or len(a) != len(b) or any(not math.isfinite(x) for x in (*a, *b)):
        raise ValueError("Speaker vectors must have matching, nonempty, finite dimensions.")
    if weight_b == 0:
        return list(a)
    if weight_b == 1:
        return list(b)
    # Preserve the upstream embedding scale, including at the two endpoints.
    return [(1 - weight_b) * x + weight_b * y for x, y in zip(a, b)]


@contextmanager
def conditioned_speaker(model, embedding):
    """Scoped shim for MLX-Audio 0.6.9's missing embedding-input argument.

    Only this adapter's privately owned model is changed. Its caller serializes
    renders; no upstream class, module, or other model instance is patched.
    Reference audio still selects x-vector generation, with ICL disabled.
    """
    original = model.extract_speaker_embedding
    model.extract_speaker_embedding = lambda *args, **kwargs: embedding
    try:
        yield
    finally:
        model.extract_speaker_embedding = original
