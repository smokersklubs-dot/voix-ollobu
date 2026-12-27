"""One eSpeak utterance per process: global library state cannot cross accounts.

Private pipe format: LE sample rate (I), then for each callback the sample
count and event count (HH), phoneme onsets (I8s) and signed 16-bit mono PCM.
"""

import ctypes as c
import os
import struct
import sys

import espeakng_loader


class Event(c.Structure):
    _fields_ = [
        ("type", c.c_int),
        ("uid", c.c_uint),
        ("char", c.c_int),
        ("length", c.c_int),
        ("position_ms", c.c_int),
        ("sample", c.c_int),
        ("user_data", c.c_void_p),
        ("symbol", c.c_char * 8),
    ]


def main():
    if sys.byteorder != "little":
        raise RuntimeError("Little endian required")
    voice, speed, pitch, gap = sys.argv[1:]
    text = sys.stdin.buffer.read(16384)
    out = sys.stdout.buffer
    lib = c.CDLL(espeakng_loader.get_library_path())
    directory = os.fsencode(os.path.dirname(espeakng_loader.get_data_path()))
    # Synchronous callback, 50 ms buffers, IPA phoneme events and DONT_EXIT.
    hz = lib.espeak_Initialize(2, 50, directory, 0x8003)
    if not 8000 <= hz <= 48000 or lib.espeak_SetVoiceByName(voice.encode()):
        raise RuntimeError("eSpeak initialization failed")
    for parameter, setting in [(1, speed), (2, 85), (3, pitch), (7, gap)]:
        if lib.espeak_SetParameter(parameter, int(setting), 0):
            raise RuntimeError("eSpeak parameter rejected")
    out.write(struct.pack("<I", hz))
    failed = False

    @c.CFUNCTYPE(c.c_int, c.c_void_p, c.c_int, c.POINTER(Event))
    def emit(wav, count, events):
        nonlocal failed
        try:
            if not wav or not count:
                return 0
            marks = []
            for event in events:
                if not event.type:
                    break
                if event.type == 7 and event.position_ms >= 0 and event.symbol:
                    marks.append(struct.pack("<I8s", event.position_ms, event.symbol))
            out.write(struct.pack("<HH", count, len(marks)))
            out.write(b"".join(marks))
            out.write(c.string_at(wav, count * 2))
            out.flush()
            return 0
        except Exception:
            failed = True
            return 1

    lib.espeak_SetSynthCallback(emit)
    # UTF-8 plus end pause, SSML and embedded phoneme commands off.
    result = lib.espeak_Synth(
        text, c.c_size_t(len(text) + 1), 0, 1, 0, 0x1001, None, None
    )
    lib.espeak_Terminate()
    if failed or result:
        raise RuntimeError("eSpeak synthesis failed")


if __name__ == "__main__":
    main()
