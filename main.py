# main.py

import capture
import time

def main():
    mc_capture = capture.MinecraftCapture(fps=30)
    mc_capture.start_capture()

    # Processing frames
    for _ in range(20):
        frame = mc_capture.get_latest_frame()

        if frame is not None:
            print(frame)

        time.sleep(0.2)


if __name__ == "__main__":
    main()
