# Reuse the builtin's type so Pyright can infer the target of zero-argument super().
from builtins import super as super

def splitSignature(signature: bytes) -> tuple[bytes, ...]: ...
