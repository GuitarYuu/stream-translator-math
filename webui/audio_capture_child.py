# Capture Windows system loopback audio in an isolated child process and
# stream raw mono float32 PCM frames to stdout. The parent UI process reads
# these frames; if the audio backend crashes this child, the UI survives and
# can restart the capture.
import os
import queue
import sys
import threading


def main() -> None:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    # Redirect log prints (INFO/WARNING from the audio getter) to stderr so
    # the binary PCM stream on stdout stays clean.
    sys.stdout = sys.stderr

    import numpy as np

    from stream_translator_gpt.audio_getter import DeviceAudioGetter

    binary_out = sys.__stdout__.buffer
    frame_queue: queue.SimpleQueue = queue.SimpleQueue()
    getter = DeviceAudioGetter(device_index=None, use_mic=False, interval=0.5)
    worker = threading.Thread(target=getter.loop, args=(frame_queue,), daemon=True)
    worker.start()

    while True:
        frame = frame_queue.get()
        if frame is None:
            break
        binary_out.write(frame.astype(np.float32).tobytes())
        binary_out.flush()
    binary_out.flush()


if __name__ == '__main__':
    main()
