# Handwritten subset for ScreenCaptureKit frame timing and output callbacks.
from typing import Final

class CMSampleBufferRef: ...

class CMTime:
    value: int
    timescale: int
    flags: int
    epoch: int

def CMTimeMake(value: int, timescale: int, /) -> CMTime: ...

kCMTimeZero: Final[CMTime]
