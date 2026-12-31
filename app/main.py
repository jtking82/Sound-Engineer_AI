"""Church Sound AI: start the app.

    python -m app.main                  Run with the real microphone and X32
    python -m app.main --simulate       Practice room: fake X32 and fake room, no hardware needed
    python -m app.main --devices        List audio devices and exit

Setup options (they are saved, so they only need giving once):
    --x32 ADDRESS   --mic NAME_OR_NUMBER   --pin PIN   --stream-matrix N
    --save-settings   save the options above and exit (used by setup.sh)

Then open the address it prints in a browser (an iPad works well).
"""

from __future__ import annotations

import argparse
import logging
import subprocess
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


def find_microphone(spec: str) -> int | None:
    """A microphone by number, or by part of its name. Returns its device number."""
    spec = spec.strip()
    if not spec:
        return None
    from audio.sources import list_input_devices

    devices = list_input_devices()
    if spec.isdigit():
        if int(spec) in {d["index"] for d in devices}:
            return int(spec)
        raise ValueError(f"No microphone is number {spec}. Run with --devices to see the list.")
    matches = [d for d in devices if spec.lower() in d["name"].lower()]
    if not matches:
        raise ValueError(f"No microphone has {spec!r} in its name. Run with --devices to see the list.")
    return matches[0]["index"]


def apply_setup_options(args, parser) -> bool:
    """Save the setup options given on the command line. Returns False if one was refused."""
    from app import settings as settings_store

    current = settings_store.load()
    data = current.to_dict()
    try:
        if args.x32 is not None:
            data["x32_host"] = args.x32
        if args.pin is not None:
            if args.pin and len(args.pin) < 4:
                raise ValueError("The PIN needs at least 4 characters.")
            data["access_pin"] = args.pin
        if args.stream_matrix is not None:
            if not 1 <= args.stream_matrix <= 6:
                raise ValueError("The stream matrix must be 1 to 6.")
            data["stream_matrix"] = args.stream_matrix
        if args.mic is not None:
            data["mic_device"] = find_microphone(args.mic)
    except ValueError as error:
        print(f"Could not save the settings: {error}", file=sys.stderr)
        return False
    except Exception as error:  # the audio library is missing or cannot list devices
        print(f"Could not look up the microphone: {error}", file=sys.stderr)
        return False
    settings_store.save(settings_store.Settings.from_dict(data))
    print(f"Saved settings to {settings_store.config_path()}")
    return True


def open_session_log(folder: Path, settings, simulated: bool, source):
    """Start this run's session log. Returns it and the handler that feeds it warnings."""
    from app.session_log import SessionLog, install_log_handler

    try:
        commit = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"], cwd=Path(__file__).resolve().parent.parent,
            capture_output=True, text=True, timeout=5, check=True).stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        commit = None
    session_log = SessionLog(folder)
    public = {k: v for k, v in settings.to_dict().items() if k not in ("access_pin", "x32_host")}
    name = getattr(source, "device_name", lambda: None)()
    public["microphone"] = name or settings.mic_device
    public["calibrated"] = settings.spl_offset_db is not None
    session_log.record("start", app=commit, simulated=simulated, settings=public)
    return session_log, install_log_handler(session_log)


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
    parser.add_argument("--x32", metavar="ADDRESS", help="the X32's IP address (saved)")
    parser.add_argument("--mic", metavar="NAME_OR_NUMBER",
                        help="the room microphone, by part of its name or its number (saved)")
    parser.add_argument("--pin", metavar="PIN", help="PIN needed to make changes from the page (saved)")
    parser.add_argument("--stream-matrix", type=int, metavar="N", help="the matrix that feeds OBS, 1 to 6 (saved)")
    parser.add_argument("--save-settings", action="store_true", help="save the options above and exit")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    if args.devices:
        show_audio_devices()
        return 0

    if not args.simulate and any(v is not None for v in (args.x32, args.mic, args.pin, args.stream_matrix)):
        if not apply_setup_options(args, parser):
            return 1
        if args.save_settings:
            return 0
    elif args.save_settings:
        parser.error("--save-settings needs at least one of --x32, --mic, --pin, --stream-matrix")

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
        # Practice settings and channel list live in a throwaway folder, so real ones are never touched.
        config_path = Path(tempfile.mkdtemp(prefix="church-sound-ai-")) / "settings.json"
        settings = Settings(x32_host=console.host, mode="suggest").validate()
        session_log, log_handler = open_session_log(config_path.parent / "sessions", settings, True, source)
        engine = Engine(settings, source, x32_port=console.port, simulated=True,
                        channels_file=config_path.parent / "channels.json", session_log=session_log)
    else:
        from audio.sources import MicSource

        settings = settings_store.load()
        source = MicSource(device=settings.mic_device)
        logs = Path(__file__).resolve().parent.parent / "logs"
        from app.pco_settings import load_pco_settings

        session_log, log_handler = open_session_log(logs / "sessions", settings, False, source)
        engine = Engine(settings, source, change_log=logs / "changes.jsonl", pco=load_pco_settings(),
                        session_log=session_log)

    def end_session() -> None:
        logging.getLogger().removeHandler(log_handler)
        session_log.close()

    port = args.port or settings.port
    try:
        server = DashboardServer(engine, host=args.host, port=port, config_path=config_path)
    except OSError as error:
        print(f"Could not start the web page on port {port}: {error}", file=sys.stderr)
        print("Another copy may already be running. Try --port 8081.", file=sys.stderr)
        end_session()
        return 1

    try:
        engine.start()
    except Exception as error:  # most often: no microphone / audio library missing
        print(f"Could not start audio: {error}", file=sys.stderr)
        print("Check the microphone is plugged in, or run with --simulate to practise.", file=sys.stderr)
        end_session()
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
        end_session()
    return 0


if __name__ == "__main__":
    sys.exit(main())
