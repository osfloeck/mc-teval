"""Generate the repository's selected ScreenCaptureKit stubs from local PyObjC."""

import argparse
import ast
from dataclasses import dataclass
from pathlib import Path

import objc
import ScreenCaptureKit as sck


@dataclass(frozen=True)
class Block:
    # The installed bridge provides the ABI types. Object types and nullability
    # come from the reviewed SDK declaration.
    argument_types: tuple[str, ...]
    nullable: bool = False


@dataclass(frozen=True)
class Method:
    selector: str
    parameters: tuple[tuple[str, str | Block | None], ...] = ()
    returns: str | None = None
    error_out: bool = False


SHAREABLE_CONTENT_HANDLER = Block(("SCShareableContent | None", "NSError | None"))
STREAM_COMPLETION_HANDLER = Block(("NSError | None",), nullable=True)
WINDOW_ARRAY_INPUT = "Sequence[SCWindow] | NSArray[SCWindow]"

# Allowlist reviewed against SCShareableContent.h and SCStream.h. Names and
# explicit annotations are curated. None delegates the annotation to metadata.
METHODS_BY_CLASS = {
    "NSObject": (Method("alloc", returns="Self"), Method("init", returns="Self | None")),
    "NSError": (Method("localizedDescription", returns="str"),),
    "SCRunningApplication": (
        Method("bundleIdentifier", returns="str"),
        Method("applicationName", returns="str"),
        Method("processID"),
    ),
    "SCWindow": (
        Method("windowID"),
        Method("frame"),
        Method("title", returns="str | None"),
        Method("windowLayer"),
        Method("owningApplication", returns="SCRunningApplication | None"),
        Method("isOnScreen"),
        Method("isActive"),
    ),
    "SCDisplay": (Method("displayID"), Method("width"), Method("height"), Method("frame")),
    "SCShareableContent": (
        Method(
            "getShareableContentWithCompletionHandler:",
            (("completion_handler", SHAREABLE_CONTENT_HANDLER),),
        ),
        Method(
            "getShareableContentExcludingDesktopWindows:onScreenWindowsOnly:completionHandler:",
            (
                ("exclude_desktop_windows", None),
                ("on_screen_windows_only", None),
                ("completion_handler", SHAREABLE_CONTENT_HANDLER),
            ),
        ),
        Method("windows", returns="NSArray[SCWindow]"),
        Method("displays", returns="NSArray[SCDisplay]"),
        Method("applications", returns="NSArray[SCRunningApplication]"),
    ),
    "SCContentFilter": (
        Method("initWithDesktopIndependentWindow:", (("window", "SCWindow"),), "Self"),
        Method(
            "initWithDisplay:excludingWindows:",
            (("display", "SCDisplay"), ("excluded", WINDOW_ARRAY_INPUT)),
            "Self",
        ),
        Method(
            "initWithDisplay:includingWindows:",
            (("display", "SCDisplay"), ("included", WINDOW_ARRAY_INPUT)),
            "Self",
        ),
        Method("pointPixelScale"),
        Method("contentRect"),
    ),
    "SCStreamConfiguration": (
        Method("new", returns="Self"),
        Method("width"),
        Method("setWidth:", (("width", None),)),
        Method("height"),
        Method("setHeight:", (("height", None),)),
        Method("minimumFrameInterval"),
        Method("setMinimumFrameInterval:", (("interval", None),)),
        Method("pixelFormat"),
        Method("setPixelFormat:", (("pixel_format", None),)),
        Method("showsCursor"),
        Method("setShowsCursor:", (("shows_cursor", None),)),
        Method("queueDepth"),
        Method("setQueueDepth:", (("queue_depth", None),)),
        Method("capturesAudio"),
        Method("setCapturesAudio:", (("captures_audio", None),)),
        Method("streamName", returns="str | None"),
        Method("setStreamName:", (("stream_name", "str | None"),)),
    ),
    "SCStream": (
        # The native id<SCStreamDelegate> protocol has optional selectors.
        # The PoC leaves checking Objective-C conformance to the bridge.
        Method(
            "initWithFilter:configuration:delegate:",
            (
                ("content_filter", "SCContentFilter"),
                ("configuration", "SCStreamConfiguration"),
                ("delegate", "Any"),
            ),
            "Self",
        ),
        Method(
            "addStreamOutput:type:sampleHandlerQueue:error:",
            (("output", "SCStreamOutput"), ("output_type", None), ("sample_handler_queue", "None")),
            error_out=True,
        ),
        Method(
            "removeStreamOutput:type:error:",
            (("output", "SCStreamOutput"), ("output_type", None)),
            error_out=True,
        ),
        Method("startCaptureWithCompletionHandler:", (("completion_handler", STREAM_COMPLETION_HANDLER),)),
        Method("stopCaptureWithCompletionHandler:", (("completion_handler", STREAM_COMPLETION_HANDLER),)),
        Method(
            "updateContentFilter:completionHandler:",
            (("content_filter", "SCContentFilter"), ("completion_handler", STREAM_COMPLETION_HANDLER)),
        ),
        Method(
            "updateConfiguration:completionHandler:",
            (("configuration", "SCStreamConfiguration"), ("completion_handler", STREAM_COMPLETION_HANDLER)),
        ),
    ),
}

# These bridge encodings are narrower than the full Objective-C type system.
# Use the metadata's BOOL override (Z) instead of guessing from the native ABI.
BRIDGE_TYPES = {
    b"v": "None",
    b"Z": "bool",
    b"B": "bool",
    b"i": "int",
    b"I": "int",
    b"q": "int",
    b"Q": "int",
    b"f": "float",
    b"d": "float",
    sck.CGRect.__typestr__: "CGRect",
}


def python_type(value_metadata, refinement=None, *, is_return=False):
    """Use bridge encodings, with reviewed refinements for erased object types."""
    encoding = value_metadata["type"]
    if isinstance(refinement, Block):
        if encoding != b"@?" or "callable" not in value_metadata:
            raise ValueError("Expected an Objective-C block with callable metadata")
        block = value_metadata["callable"]
        context, *arguments = block["arguments"]
        if context["type"] != b"^v" or len(arguments) != len(refinement.argument_types):
            raise ValueError("Block arity or implicit context differs from the reviewed signature")
        parameters = ", ".join(
            python_type(argument, annotation)
            for argument, annotation in zip(arguments, refinement.argument_types, strict=True)
        )
        result = python_type(block["retval"], is_return=True)
        annotation = f"Callable[[{parameters}], {result}]"
        if refinement.nullable:
            annotation += " | None"
        return annotation

    if refinement is not None:
        if encoding != b"@":
            raise ValueError(f"Expected an object encoding for {refinement}, got {encoding!r}")
        return refinement

    if encoding == b"{CMTime=qiIq}":
        # Importing CoreMedia registers its struct wrapper. Before registration,
        # the bridge returns a tuple. The setter also accepts four-item lists.
        annotation = "CMTime | _CMTimeTuple"
        return annotation if is_return else f"{annotation} | list[int]"

    if encoding not in BRIDGE_TYPES:
        raise ValueError(f"No reviewed Python type for bridge encoding {encoding!r}")
    return BRIDGE_TYPES[encoding]


def render_method(cls, spec):
    name = spec.selector.replace(":", "_")
    # PyObjC's ordinary class lookup finds a class selector for NSObject.init.
    # The initializer we want is the instance selector.
    method_owner = cls.pyobjc_instanceMethods if name == "init" else cls
    method = getattr(method_owner, name)
    metadata = method.__metadata__()
    if method.selector.decode("ascii") != spec.selector:
        raise ValueError("Selector differs from the reviewed name")
    if metadata.get("hidden") or metadata.get("suggestion"):
        raise ValueError("Selector is hidden or has an availability warning")

    # The raw signature has a return type, self and _cmd before user arguments.
    # Metadata keeps self and _cmd in its argument list too.
    arguments = metadata["arguments"][2:]
    native_parameter_count = len(objc.splitSignature(method.native_signature)) - 3
    expected_parameter_count = len(spec.parameters) + int(spec.error_out)
    if len(arguments) != expected_parameter_count or len(arguments) != native_parameter_count:
        raise ValueError("Argument count differs from the reviewed signature")
    if spec.error_out:
        *arguments, error = arguments
        if error["type"] != b"o^@":
            raise ValueError("Expected a trailing NSError output pointer in bridge metadata")

    parameter_list = ["cls" if method.isClassMethod else "self"]
    for (parameter, refinement), argument in zip(spec.parameters, arguments, strict=True):
        parameter_list.append(f"{parameter}: {python_type(argument, refinement)}")
    returns = python_type(metadata["retval"], spec.returns, is_return=True)
    if spec.error_out:
        # Passing None to an out pointer asks PyObjC to return the output value.
        parameter_list.append("error: None")
        returns = f"tuple[{returns}, NSError | None]"
    parameter_list.append("/")
    lines = ["    @classmethod"] if method.isClassMethod else []
    signature = f"    def {name}({', '.join(parameter_list)}) -> {returns}: ..."
    if len(signature) <= 100:
        lines.append(signature)
    else:
        lines.append(f"    def {name}(")
        lines.extend(f"        {parameter}," for parameter in parameter_list)
        lines.append(f"    ) -> {returns}: ...")
    return lines


def render_stub():
    lines = [
        "# Generated by tools/generate_screencapturekit_stubs.py.",
        "# Positional names, object refinements, and nullability are curated in METHODS_BY_CLASS.",
        "from collections.abc import Callable, Iterator, Sequence",
        "from typing import Any, ClassVar, Final, Generic, NewType, Protocol, Self, TypeVar, overload",
        "",
        "from CoreMedia import CMSampleBufferRef, CMTime",
        "",
        '_Element = TypeVar("_Element", covariant=True)',
        "_CMTimeTuple = tuple[int, int, int, int]",
    ]
    for class_name, methods in METHODS_BY_CLASS.items():
        cls = getattr(sck, class_name)
        if class_name == "NSObject":
            lines.extend(("", "", "class NSObject:"))
        else:
            (base,) = cls.__bases__
            if base.__name__ not in METHODS_BY_CLASS:
                raise ValueError(f"No stub for {class_name}'s base {base.__name__}")
            lines.extend(("", "", f"class {class_name}({base.__name__}):"))
        for spec in methods:
            try:
                lines.extend(render_method(cls, spec))
            except (AttributeError, ValueError) as error:
                raise ValueError(f"{class_name}.{spec.selector}: {error}") from error

    # These reviewed exports include the protocol, constants, and minimal views
    # of the Foundation array and CoreFoundation geometry types.
    lines.extend((
        "", "", 'SCStreamOutputType = NewType("SCStreamOutputType", int)',
        "SCStreamOutputTypeScreen: Final[SCStreamOutputType]",
        "SCStreamOutputTypeAudio: Final[SCStreamOutputType]",
        "SCStreamOutputTypeMicrophone: Final[SCStreamOutputType]",
        "", "", 'SCStreamFrameInfo = NewType("SCStreamFrameInfo", str)',
        "SCStreamFrameInfoStatus: Final[SCStreamFrameInfo]",
        "SCStreamFrameInfoDisplayTime: Final[SCStreamFrameInfo]",
        "SCStreamFrameInfoContentScale: Final[SCStreamFrameInfo]",
        "SCStreamFrameInfoScaleFactor: Final[SCStreamFrameInfo]",
        "SCStreamFrameInfoContentRect: Final[SCStreamFrameInfo]",
        "SCStreamFrameInfoDirtyRects: Final[SCStreamFrameInfo]",
        "", "", 'SCFrameStatus = NewType("SCFrameStatus", int)',
        "SCFrameStatusComplete: Final[SCFrameStatus]",
        "SCFrameStatusIdle: Final[SCFrameStatus]",
        "SCFrameStatusBlank: Final[SCFrameStatus]",
        "SCFrameStatusSuspended: Final[SCFrameStatus]",
        "SCFrameStatusStarted: Final[SCFrameStatus]",
        "SCFrameStatusStopped: Final[SCFrameStatus]",
        "", "", "# PyObjC 13+ accepts this formal Objective-C protocol as a base class.",
        "class SCStreamOutput(Protocol):",
        "    def stream_didOutputSampleBuffer_ofType_(",
        "        self, stream: SCStream, sample_buffer: CMSampleBufferRef, output_type: SCStreamOutputType, /",
        "    ) -> None: ...",
        "", "", "# Reviewed bridge types re-exported by ScreenCaptureKit.",
        "class NSArray(NSObject, Generic[_Element]):",
        "    def __len__(self) -> int: ...",
        "    def __iter__(self) -> Iterator[_Element]: ...",
        "    @overload",
        "    def __getitem__(self, index: int, /) -> _Element: ...",
        "    @overload",
        "    def __getitem__(self, index: slice, /) -> list[_Element]: ...",
        "", "", "class CGPoint:", "    x: float", "    y: float",
        "", "", "class CGSize:", "    width: float", "    height: float",
        "", "", "class CGRect:", "    __typestr__: ClassVar[bytes]", "    origin: CGPoint", "    size: CGSize",
    ))
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="check the checked-in stub without writing")
    args = parser.parse_args()
    destination = Path(__file__).resolve().parents[1] / "typings" / "ScreenCaptureKit" / "__init__.pyi"
    try:
        stub = render_stub()
        ast.parse(stub, filename=str(destination))
        if args.check:
            if not destination.is_file() or destination.read_text(encoding="utf-8") != stub:
                parser.exit(1, f"{destination} differs from the local generation result\n")
        else:
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(stub, encoding="utf-8")
    except (AttributeError, SyntaxError, ValueError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
