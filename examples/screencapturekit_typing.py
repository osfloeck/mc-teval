# pyright: strict

"""Type-check these examples without starting screen capture."""

from typing import assert_type

from CoreMedia import CMSampleBufferRef, CMTime, CMTimeMake
from ScreenCaptureKit import (
    NSError,
    NSObject,
    SCContentFilter,
    SCShareableContent,
    SCStream,
    SCStreamConfiguration,
    SCStreamOutput,
    SCStreamOutputType,
    SCStreamOutputTypeScreen,
    SCWindow,
)


def list_minecraft_windows(content: SCShareableContent | None, error: NSError | None) -> None:
    if error is not None:
        print(error.localizedDescription())
    if content is None:
        return

    for window in content.windows():
        assert_type(window, SCWindow)
        title = assert_type(window.title(), str | None)
        if title is not None and "Minecraft" in title:
            print(title, window.frame().size.width)


def request_windows() -> None:
    SCShareableContent.getShareableContentWithCompletionHandler_(list_minecraft_windows)


def make_configuration() -> SCStreamConfiguration:
    configuration = SCStreamConfiguration.new()
    configuration.setWidth_(1280)
    configuration.setHeight_(720)
    configuration.setShowsCursor_(False)
    configuration.setMinimumFrameInterval_(CMTimeMake(1, 30))
    assert_type(configuration.minimumFrameInterval(), CMTime | tuple[int, int, int, int])
    assert_type(configuration.width(), int)
    return configuration


def make_stream(window: SCWindow) -> SCStream:
    content_filter = SCContentFilter.alloc().initWithDesktopIndependentWindow_(window)
    stream = SCStream.alloc().initWithFilter_configuration_delegate_(
        content_filter, make_configuration(), None
    )
    return assert_type(stream, SCStream)


def start_stream(stream: SCStream) -> None:
    def on_started(error: NSError | None) -> None:
        if error is not None:
            print(error.localizedDescription())

    stream.startCaptureWithCompletionHandler_(on_started)


class FrameReceiver(NSObject, SCStreamOutput):
    latest_screen_sample: CMSampleBufferRef | None = None

    def stream_didOutputSampleBuffer_ofType_(
        self, stream: SCStream, sample_buffer: CMSampleBufferRef, output_type: SCStreamOutputType, /
    ) -> None:
        if output_type == SCStreamOutputTypeScreen:
            self.latest_screen_sample = sample_buffer


def attach_screen_output(stream: SCStream) -> FrameReceiver:
    receiver = FrameReceiver()
    success, error = stream.addStreamOutput_type_sampleHandlerQueue_error_(
        receiver, SCStreamOutputTypeScreen, None, None
    )
    if not success:
        message = error.localizedDescription() if error is not None else "Could not add screen output"
        raise RuntimeError(message)
    return receiver
