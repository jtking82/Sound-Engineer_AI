"""Church Sound AI: the live mix assistant.

Try it with no hardware (simulated X32 and a fake room):

    python -m app.main --simulate

With the real X32 Compact and a microphone:

    python -m app.main --x32 192.168.1.50 --mic UMIK

Then open the address it prints on an iPad or laptop on the same network.
"""

from __future__ import annotations

import argparse
import logging
import signal
import socket
import sys
import threading
import time

from ai.advisor import Settings
from ai.engine import AssistantEngine
from app.server import Dashboard
from audio.bands import analyze_block
from audio.synthetic import PROFILES, EqBand, FakeRoom
from mixer import scales
from mixer.simulator import SimulatedX32
from mixer.x32 import X32Client

log = logging.getLogger("app")


def parse_args(argv=None) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="python -m app.main", description="Church Sound AI mix assistant")
    p.add_argument("--simulate", action="store_true",
                   help="use a built-in simulated X32 (no console needed)")
    p.add_argument("--x32", metavar="ADDRESS", help="IP address of the X32 Compact")
    p.add_argument("--mic", metavar="NAME_OR_NUMBER",
                   help='room microphone, e.g. "UMIK" or 2 (default: the system default input)')
    p.add_argument("--room", choices=list(PROFILES),
                   help="use a fake room instead of a microphone (default with --simulate)")
    p.add_argument("--stream-matrix", type=int, default=1, metavar="N",
                   help="X32 matrix that feeds OBS for the stream (default 1)")
    p.add_argument("--target-level", type=float, metavar="DB",
                   help="room level to aim for, in mic dBFS (or set it from the dashboard)")
    p.add_argument("--port", type=int, default=8080, help="dashboard port (default 8080)")
    p.add_argument("--pin", help="require this PIN for any change made from the dashboard")
    p.add_argument("--log-file", default="logs/changes.jsonl", help="where to record every change")
    p.add_argument("--list-devices", action="store_true", help="list audio devices and exit")
    p.add_argument("-v", "--verbose", action="store_true")
    args = p.parse_args(argv)
    if not args.list_devices and not args.simulate and not args.x32:
        p.error("give --x32 ADDRESS for the real console, or --simulate to try it out")
    if args.simulate and args.x32:
        p.error("choose either --simulate or --x32, not both")
    return args


def local_address() -> str:
    """Best guess at this computer's address on the local network."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            return s.getsockname()[0]
    except OSError:
        return "localhost"


def console_follower(console: SimulatedX32):
    """Lets the fake room hear the simulated console's Main fader and EQ."""
    def mixer():
        state = console.snapshot()
        bands = [EqBand(scales.eq_freq_to_hz(state[f"/main/st/eq/{b}/f"]),
                        scales.eq_gain_to_db(state[f"/main/st/eq/{b}/g"]),
                        scales.eq_q_to_value(state[f"/main/st/eq/{b}/q"]),
                        int(state[f"/main/st/eq/{b}/type"]))
                 for b in range(1, 7)] if state.get("/main/st/eq/on") else []
        on = state.get("/main/st/mix/on", 1)
        return (scales.fader_to_db(state["/main/st/mix/fader"]) if on else -90.0), bands
    return mixer


def analysis_loop(source, engine: AssistantEngine, stop: threading.Event) -> None:
    while not stop.is_set():
        try:
            block = source.read()
            engine.process(analyze_block(block, source.sample_rate))
        except Exception:
            log.exception("Audio analysis problem; retrying")
            stop.wait(1.0)


def refresh_loop(engine: AssistantEngine, stop: threading.Event) -> None:
    """Re-read the console now and then, in case a pushed change was missed."""
    while not stop.wait(30.0):
        engine.refresh_mixer()


def main(argv=None) -> int:
    args = parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")

    if args.list_devices:
        from audio.capture import show_audio_devices
        show_audio_devices()
        return 0

    console = None
    if args.simulate:
        console = SimulatedX32().start()
        client = X32Client(console.host, console.port).start()
    else:
        client = X32Client(args.x32).start()

    settings = Settings(target_level_db=args.target_level)
    if args.simulate and args.target_level is None:
        settings.target_level_db = -24.0  # the fake room's normal level
    engine = AssistantEngine(client, settings, stream_matrix=args.stream_matrix,
                             log_path=args.log_file)

    if engine.refresh_mixer():
        info = client.console_info if client.check_connection() else ()
        log.info("Connected to the X32%s", f" ({info[1]}, firmware {info[3]})" if len(info) >= 4 else "")
    else:
        log.warning("The X32 at %s is not answering. The dashboard will show when it connects.",
                    args.x32)

    use_fake_room = args.room is not None or (args.simulate and args.mic is None)
    if use_fake_room:
        follower = console_follower(console) if console else None
        source = FakeRoom(args.room or "balanced", mixer=follower)
    else:
        from audio.capture import MicCapture
        try:
            source = MicCapture(args.mic)
        except Exception as error:  # missing mic, PortAudio or permission
            print(f"\n  Could not start the room microphone: {error}")
            print("  Check that it's plugged in, then start again.")
            print("  To see the microphones this computer has, run: python -m app.main --list-devices\n")
            client.close()
            return 1
    engine.source_name = source.name
    log.info("Listening to: %s", source.name)

    stop = threading.Event()
    threads = [threading.Thread(target=analysis_loop, args=(source, engine, stop), daemon=True),
               threading.Thread(target=refresh_loop, args=(engine, stop), daemon=True)]
    for thread in threads:
        thread.start()

    dashboard = Dashboard(engine, port=args.port, room=source if use_fake_room else None,
                          pin=args.pin).start()
    print(f"\n  Dashboard: http://{local_address()}:{dashboard.port}"
          f"   (on this computer: http://localhost:{dashboard.port})")
    print("  Starting in Monitor mode: nothing on the console will change until you choose.")
    print("  Press Ctrl+C to stop.\n")

    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    try:
        while not stop.is_set():
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    stop.set()
    dashboard.close()
    source.close()
    client.close()
    if console:
        console.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
