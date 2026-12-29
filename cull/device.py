"""Which part of this computer the models run on: an NVIDIA card, the graphics of a Mac's own chip, or the processor. And how much it can take at once.
The answers of the models are the same everywhere, up to the last digits; only the time differs. KEEPERS_DEVICE=cpu tries the program without a card."""
import contextlib
import functools
import os


@functools.cache
def name():
    """"cuda", "mps" or "cpu"."""
    import torch
    wish = os.environ.get("KEEPERS_DEVICE")
    if wish:
        return wish
    return "cuda" if torch.cuda.is_available() else "mps" if torch.backends.mps.is_available() else "cpu"


def kind(wide=False):
    """The numbers that a model reckons with: half the size on a graphics card, which is twice as fast there and slow on a processor.
    wide: for a model whose numbers grow too large for float16."""
    import torch
    return torch.float32 if name() == "cpu" else torch.bfloat16 if wide else torch.float16


def ready(net, to=None):
    """The model on its place, for answers only."""
    net = net.to(name()).eval()
    return net.to(to) if to is not None else net


def mixed():
    """For a model that keeps its large numbers and reckons with small ones where that does no harm."""
    import torch
    return contextlib.nullcontext() if name() == "cpu" else torch.autocast(name(), dtype=torch.float16)


@functools.cache
def room():
    """The memory that the models can use, in bytes."""
    import torch
    if name() == "cuda":
        return torch.cuda.get_device_properties(0).total_memory
    import system
    return system.memory() // 2


def batch(most):
    """How many photos at once: most of them with 8 GB, fewer with less. On a processor many at once are not faster."""
    return max(1, min(4, most) if name() == "cpu" else min(most, round(most * room() / 7.5e9)))


def averages(x, grid):
    """The average in each part of a grid. The graphics of a Mac can only do it when the grid divides the picture exactly, so there the processor does."""
    import torch
    return torch.nn.functional.adaptive_avg_pool2d(x.cpu() if name() == "mps" else x, grid)


def onnx():
    """What ONNX Runtime may use, the best first. On a Mac the processor: Apple's own way (CoreML) takes these models only in part."""
    return (["CUDAExecutionProvider"] if name() == "cuda" else []) + ["CPUExecutionProvider"]


def yolo():
    """How Ultralytics is told the same."""
    return dict(device=0 if name() == "cuda" else name(), quantize=None if name() == "cpu" else 16)
