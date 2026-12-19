"""Church Sound AI: start the app.

    python -m app.main                  Run with the real microphone and X32
    python -m app.main --simulate       Practice room: fake X32 and fake room, no hardware needed
    python -m app.main --devices        List audio devices and exit

Then open the address it prints in a browser (an iPad works well).
"""

from __future__ import annotations

import argparse
import logging
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path


def show_audio_devices() -> None:
    """Display available audio hardware."""
    import sounddevice as sd

    print("=" * 55)
    print("          CHURCH SOUND AI - SYSTEM INSPECTOR")
    print("=" * 55)
    print(f"\nSystem check: {datetime.now():%Y-%m-%d %H:%M:%S}")
    print("\nAVAILABLE AUDIO DEVICES")
    print("-" * 55)

    devices = sd.query_devices()
    if len(devices) == 0:
        print("No audio devices detected.")
        return

    for index, device in enumerate(devices):
        print(f"\nDevice {index}: {device['name']}")
        print(f"  Host API: {sd.query_hostapis(device['hostapi'])['name']}")
        print(f"  Input channels: {device['max_input_channels']}")
        print(f"  Output channels: {device['max_output_channels']}")
        print(f"  Default sample rate: {device['default_samplerate']} Hz")

    print("\nDEFAULT AUDIO SETTINGS")
    print("-" * 55)
    print(f"Default input:  {sd.default.device[0]}")
    print(f"Default output: {sd.default.device[1]}")
    print("\nSystem inspection complete.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.main", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--simulate", action="store_true",
                        help="use a pretend X32 and a pretend room (nothing real is touched)")
    parser.add_argument("--scenario", default="muddy",
                        help="starting room for --simulate: balanced, muddy, harsh, boomy, loud, clipping, silent")
    parser.add_argument("--devices", action="store_true", help="list audio devices and exit")
    parser.add_argument("--port", type=int, help="web page port (default from settings, 8080)")
    parser.add_argument("--host", default="0.0.0.0",
                        help="network address to listen on (default: all, so an iPad can connect)")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    if args.devices:
        show_audio_devices()
        return 0

    from app import settings as settings_store
    from app.engine import Engine
    from app.server import DashboardServer, local_addresses

    cleanup = []
    config_path = None
    if args.simulate:
        from app.settings import Settings
        from app.simulation import SimulatedRoom
        from audio.sources import SCENARIOS, SyntheticSource
        from mixer.x32_simulator import X32Simulator

        if args.scenario not in SCENARIOS:
            parser.error(f"unknown scenario {args.scenario!r}; choose from {', '.join(SCENARIOS)}")
        console = X32Simulator().start()
        source = SyntheticSource(args.scenario)
        room = SimulatedRoom(console, source).start()
        cleanup += [room.stop, console.stop]
        # Practice settings live in a throwaway folder so real settings are never touched.
        config_path = Path(tempfile.mkdtemp(prefix="church-sound-ai-")) / "settings.json"
        settings = Settings(x32_host=console.host, mode="suggest").validate()
        engine = Engine(settings, source, x32_port=console.port, simulated=True)
    else:
        from audio.sources import MicSource

        settings = settings_store.load()
        source = MicSource(device=settings.mic_device)
        engine = Engine(settings, source)

    port = args.port or settings.port
    try:
        server = DashboardServer(engine, host=args.host, port=port, config_path=config_path)
    except OSError as error:
        print(f"Could not start the web page on port {port}: {error}", file=sys.stderr)
        print("Another copy may already be running. Try --port 8081.", file=sys.stderr)
        return 1

    try:
        engine.start()
    except Exception as error:  # most often: no microphone / audio library missing
        print(f"Could not start audio: {error}", file=sys.stderr)
        print("Check the microphone is plugged in, or run with --simulate to practise.", file=sys.stderr)
        return 1
    server.start()

    print()
    print("Church Sound AI is running" + (" in practice mode (nothing real is touched)." if args.simulate else "."))
    print(f"  On this computer:  http://localhost:{server.port}")
    for address in local_addresses():
        print(f"  On the iPad:       http://{address}:{server.port}")
    if not args.simulate and not settings.x32_host:
        print("  Open Settings in the page and enter the X32's address to get started.")
    print("Press Ctrl+C to stop.\n")

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\nStopping.")
    finally:
        server.stop()
        engine.stop()
        for step in cleanup:
            step()
    return 0


if __name__ == "__main__":
    sys.exit(main())
