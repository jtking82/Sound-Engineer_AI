import sounddevice as sd
import numpy as np


def analyze_microphone(duration=5, sample_rate=44100):
    """Capture audio and measure its signal level."""

    print("\nChurch Sound AI - Microphone Test")
    print("-" * 40)

    print(f"Recording for {duration} seconds...")

    try:
        recording = sd.rec(
            int(duration * sample_rate),
            samplerate=sample_rate,
            channels=1,
            dtype="float32",
            device=0
        )

        sd.wait()

        peak = np.max(np.abs(recording))
        rms = np.sqrt(np.mean(recording ** 2))

        clipped_samples = np.sum(np.abs(recording) >= 1.0)
        clipping_percentage = (clipped_samples / recording.size) * 100

        print("\nRecording complete.")
        print(f"Peak level: {peak:.6f}")
        print(f"RMS level:  {rms:.6f}")
        print(f"Clipped samples: {clipped_samples}")
        print(f"Clipping percentage: {clipping_percentage:.4f}%")

        if rms < 0.001:
            print("Signal status: TOO QUIET")
        elif clipping_percentage >= 1.0:
            print("Signal status: CRITICAL - Excessive clipping")
        elif clipping_percentage > 0:
            print("Signal status: WARNING - Clipping detected")
        else:
            print("Signal status: CLEAN - No clipping detected")

        return recording

    except Exception as error:
        print(f"\nAudio capture failed: {error}")
        return None


if __name__ == "__main__":
    analyze_microphone()
