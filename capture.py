# capture.py

from numpy import ndarray
import time, threading
from AppKit import NSApplication
from CoreMedia import (
    CMTimeMake,
    CMSampleBufferRef,
    CMSampleBufferGetImageBuffer,
    CMSampleBufferGetSampleAttachmentsArray,
)
from Quartz import CoreVideo
from ScreenCaptureKit import (
    SCShareableContent,
    SCStreamConfiguration,
    SCStream,
    NSError,
    SCWindow,
    SCContentFilter,
    NSObject,
    SCStreamOutput,
    SCStreamOutputType,
    SCStreamOutputTypeScreen,
    SCStreamFrameInfoStatus, SCFrameStatusComplete,
)
import numpy as np


class MinecraftCapture:
    def __init__(self, *, fps: int = 30):
        self.fps = fps
        self._receiver: FrameReceiver | None = None
        self._stream: SCStream | None = None

    def start_capture(self):
        if self._stream is not None:
            raise RuntimeError("Capture has already started?")

        NSApplication.sharedApplication()

        window = get_shareable_content()
        self._stream = create_stream(window, fps=self.fps)
        self._receiver = attach_screen(self._stream)
        start_stream(self._stream)


    def get_latest_frame(self) -> ndarray | None:
        if self._receiver is None:
            raise RuntimeError("Capture has not started?")

        latest = self._receiver.latest_buffer
        if latest is not None:
            return sample_buffer_to_ndarray(latest)
        return None


class FrameReceiver(NSObject, SCStreamOutput):
    latest_buffer: CMSampleBufferRef | None = None

    def stream_didOutputSampleBuffer_ofType_(
            self,
            stream: SCStream,
            sample_buffer: CMSampleBufferRef,
            output_type: SCStreamOutputType) -> None:
        if output_type == SCStreamOutputTypeScreen:
            self.latest_buffer = sample_buffer


def get_shareable_content() -> SCWindow:
    mc_window: SCWindow | None = None
    content_ready = threading.Event()

    def completion_handler(content: SCShareableContent | None, error: NSError | None):
        nonlocal mc_window

        if content is not None:
            for window in content.windows():
                title = window.title()
                if title is None or "Minecraft" not in title:
                    continue

                owner = window.owningApplication()
                if owner is not None and owner.applicationName() == "java" and window.isOnScreen():
                    mc_window = window
                    break
        if error is not None:
            print(f"error: {error}")

        content_ready.set()  # let other threads know we are done

    SCShareableContent.getShareableContentWithCompletionHandler_(completion_handler)
    content_ready.wait(timeout=5.0)

    if mc_window is None:
        raise RuntimeError("(fatal) Could not find Minecraft window!")
    return mc_window


def create_stream(window: SCWindow, fps: int) -> SCStream:
    content_filter = SCContentFilter.alloc().initWithDesktopIndependentWindow_(window)

    stream_width: int = round(content_filter.contentRect().size.width * content_filter.pointPixelScale())
    stream_height: int = round(content_filter.contentRect().size.height * content_filter.pointPixelScale())

    stream_config = SCStreamConfiguration.new()
    stream_config.setPixelFormat_(CoreVideo.kCVPixelFormatType_32BGRA)
    stream_config.setWidth_(stream_width)
    stream_config.setHeight_(stream_height)
    stream_config.setShowsCursor_(False)
    stream_config.setMinimumFrameInterval_(CMTimeMake(1, fps))
    # TODO(oskar): stream_config.setQueueDepth_(5)
    # TODO(oskar): stream_config.setPixelFormat_

    return SCStream.alloc().initWithFilter_configuration_delegate_(content_filter, stream_config, None)


def attach_screen(stream: SCStream | None) -> FrameReceiver:
    if stream is None:
        raise RuntimeError("(fatal) Stream is none, failed to attach screen!")

    receiver = FrameReceiver()

    success, _ = stream.addStreamOutput_type_sampleHandlerQueue_error_(
        receiver, SCStreamOutputTypeScreen, None, None)
    if not success:
        raise RuntimeError("(fatal) Failed to attach stream to FrameReceiver")

    return receiver


def start_stream(stream: SCStream):
    stream_ready = threading.Event()

    def stream_handler(error: NSError | None) -> None:
        if error is not None:
            raise RuntimeError(f"(fatal) Stream completion handler error {error}")
        stream_ready.set()

    stream.startCaptureWithCompletionHandler_(stream_handler)

    if not stream_ready.wait(timeout=5.0):
        raise TimeoutError("(fatal) Stream took longer than 5s to start!")


def sample_buffer_to_ndarray(frame: CMSampleBufferRef) -> ndarray | None:
    attachments = CMSampleBufferGetSampleAttachmentsArray(frame, False)
    if not attachments or attachments[0].get(SCStreamFrameInfoStatus) != SCFrameStatusComplete:
        return None

    image = CMSampleBufferGetImageBuffer(frame)
    if not isinstance(image, CoreVideo.CVPixelBufferRef):
        return None

    if CoreVideo.CVPixelBufferGetPixelFormatType(image) != CoreVideo.kCVPixelFormatType_32BGRA:
        raise NotImplementedError(f"Unsupported pixel format (not 32BGRA): {image}")

    width = CoreVideo.CVPixelBufferGetWidth(image)
    height = CoreVideo.CVPixelBufferGetHeight(image)
    row_bytes = CoreVideo.CVPixelBufferGetBytesPerRow(image)

    status = CoreVideo.CVPixelBufferLockBaseAddress(image, CoreVideo.kCVPixelBufferLock_ReadOnly)
    if status != CoreVideo.kCVReturnSuccess:
        raise RuntimeError(f"Could not lock pixel buffer ({status})")

    try:
        address = CoreVideo.CVPixelBufferGetBaseAddress(image)
        if address is None:
            return None

        with address.as_buffer(row_bytes * height).toreadonly() as pixel_buffer:
            image_view = np.ndarray(shape=(height, width, 4),
                                    dtype=np.uint8,
                                    buffer=pixel_buffer,
                                    strides=(row_bytes, 4, 1))

            # this converts the BGRA format to RGB and drops alpha
            return image_view[:, :, 2::-1].copy()
    except Exception:
        return None
    finally:
        CoreVideo.CVPixelBufferUnlockBaseAddress(image, CoreVideo.kCVPixelBufferLock_ReadOnly)




def main():
    pass


if __name__ == "__main__":
    print("Running capture.py directly..")
    main()
