from objc import super
import sys, time, threading
from AppKit import NSApplication
from CoreMedia import (
    CMTimeMake, 
    CMSampleBufferRef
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
    SCStreamOutputTypeScreen
)

class FrameReceiver(NSObject, SCStreamOutput):
    
    def init(self):
        self = super().init()
        if self is not None:
            self.latest_sample: CMSampleBufferRef | None = None
            self.sample_ready = threading.Event()
        return self
    
    def stream_didOutputSampleBuffer_ofType_(
        self, 
        stream: SCStream, 
        sample_buffer: CMSampleBufferRef, 
        output_type: SCStreamOutputType) -> None:
        
        if output_type == SCStreamOutputTypeScreen:
            self.latest_sample = sample_buffer
            self.sample_ready.set()


def attach_screen(stream: SCStream) -> FrameReceiver:
    receiver = FrameReceiver()
    success, _ = stream.addStreamOutput_type_sampleHandlerQueue_error_(
        receiver, SCStreamOutputTypeScreen, None, None)
    if not success:
        raise RuntimeError("(fatal) Failed to attach stream to FrameReceiver")
    
    receiver.sample_ready.wait(5.0)
    
    return receiver
    

def get_shareable_content() -> SCWindow | None:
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
                if owner is not None and owner.applicationName() == "java":
                    mc_window = window
                    break
        if error is not None:
            print(f"error: {error}")
        
        content_ready.set() # let other threads know we are done
    
    SCShareableContent.getShareableContentWithCompletionHandler_(completion_handler)
    content_ready.wait(timeout=5.0)
        
    if mc_window is not None:
        return mc_window


def start_stream(window) -> tuple[SCStream | None, NSError | None]:
    stream_error = None
    content_filter = SCContentFilter.alloc().initWithDesktopIndependentWindow_(window)
   
    stream_width: int = round(content_filter.contentRect().size.width * content_filter.pointPixelScale())
    stream_height: int = round(content_filter.contentRect().size.height * content_filter.pointPixelScale())
        
    stream_config = SCStreamConfiguration.new()
    stream_config.setPixelFormat_(CoreVideo.kCVPixelFormatType_32BGRA)
    stream_config.setWidth_(stream_width)
    stream_config.setHeight_(stream_height)
    stream_config.setShowsCursor_(False)
    stream_config.setMinimumFrameInterval_(CMTimeMake(1, 30)) # 30 FPS
    # TODO(oskar): stream_config.setQueueDepth_(5)
    # TODO(oskar): stream_config.setPixelFormat_
    
    stream = SCStream.alloc().initWithFilter_configuration_delegate_(content_filter, stream_config, None)
    stream_ready = threading.Event()
    
    def stream_handler(error: NSError | None) -> None:
        nonlocal stream_error
        if error is not None:
            print(f"(fatal) Stream completion handler error {error}")
            stream_error = error
        stream_ready.set()
        return None

    stream.startCaptureWithCompletionHandler_(stream_handler)
    startup_completed = stream_ready.wait(timeout=5.0)
    
    if not startup_completed:
        stream = None
    
    return stream, stream_error


def main():
    # Connect process to MacOS WindowServer
    NSApplication.sharedApplication()
    
    # Discover Minecraft window
    mc_window = get_shareable_content()
    if mc_window is None:
        sys.exit("(fatal) Exiting early, cannot find Minecraft window!")
    else: 
        print(f"(success) Found Minecraft at {mc_window.frame().origin}")
    
    # Begin streaming
    stream, err = start_stream(mc_window)
    if stream is None or err is not None:
        sys.exit("(fatal) Exiting early, stream failed to start!")

    # Attach frame receiver to our stream
    receiver = attach_screen(stream)
    
    #time.sleep(5)
    
    print(receiver.latest_sample)

    
    
    
    
    
    
    
if __name__ == "__main__":
    
    # TODO: Specify the minimum frame interval from user input for
    # testing higher FPS frame detection performance etc
    
    main()
