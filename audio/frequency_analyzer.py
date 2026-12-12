import numpy as np

# Create a sample audio signal
sample_rate = 44100
duration = 1.0

# Generate time values
time = np.linspace(0, duration, sample_rate, endpoint=False)

# Create two frequencies
frequency_1 = 440
frequency_2 = 1000

# Combine the two signals
signal = (
    0.7 * np.sin(2 * np.pi * frequency_1 * time)
    + 0.3 * np.sin(2 * np.pi * frequency_2 * time)
)

print("Church Sound AI - Frequency Analysis")
print("----------------------------------------")

print(f"Sample rate: {sample_rate} Hz")
print(f"Duration: {duration} seconds")
print(f"Number of samples: {len(signal)}")

# Perform FFT
fft_result = np.fft.rfft(signal)

# Calculate corresponding frequencies
frequencies = np.fft.rfftfreq(
    len(signal),
    d=1 / sample_rate
)

# Calculate magnitude
magnitude = np.abs(fft_result)

# Convert magnitude to relative decibels.
# These are not calibrated dB SPL measurements.
magnitude_db = 20 * np.log10(np.maximum(magnitude, 1e-10))

# Find the strongest frequency components
strongest_indices = np.argsort(magnitude)[-10:][::-1]

print("\nTop 10 frequency components:")
print("--------------------------------")

for index in strongest_indices:
    print(
        f"Frequency: {frequencies[index]:8.1f} Hz | "
        f"Magnitude: {magnitude[index]:.2f} | "
        f"Level: {magnitude_db[index]:.2f} dB"
    )
