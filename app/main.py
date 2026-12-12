import sounddevice as sd
from datetime import datetime


def show_audio_devices():
    """Display available audio hardware."""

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


if __name__ == "__main__":
    show_audio_devices()
