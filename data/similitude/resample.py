from pydub import AudioSegment
import os
def convert_to_mono_16khz(input_wav_path, output_wav_path):
    # Load the audio file
    audio = AudioSegment.from_file(input_wav_path)

    # Convert to mono
    mono_audio = audio.set_channels(1)

    # Set the frame rate to 16kHz
    audio_16k = mono_audio.set_frame_rate(16000)

    # Export the modified audio file
    audio_16k.export(output_wav_path, format="wav")


# write a function to list all file of an dir
def listdir(path):
    return os.listdir(path)


print("Hi")

path = "./audio_dendi/female"

