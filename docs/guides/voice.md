# Voice

Two separate parts, both off by default and both running on the CPU, so they never compete with the chat model for the GPU:

- **Spoken replies** read the agent's answers aloud.
- **Voice typing** turns what you say into the message.

## Spoken replies

### Choose a voice engine

| Engine | Option | Size | Notes |
|---|---|---|---|
| Qwen3-TTS 1.7B | `qwen3-tts` (default) | 4 GB | Natural, and copies a voice from a short clip. Slower than real time on a CPU |
| Piper | `piper` | about 80 MB with a voice | Clear and fast on any CPU |
| KittenTTS | `kittentts` | 25 to 80 MB | The smallest, for weak hardware |

On a machine with less than 24 GiB of memory, the installer suggests Piper.

```bash
local-coworker add voice                 # Qwen3-TTS
local-coworker add voice --tts piper     # or another engine
```

Qwen3-TTS is installed in its own Python environment from a hash-locked file, and its weights are pinned by commit and SHA-256.

### Give Qwen3-TTS a voice

Qwen3-TTS has no built-in voice: it copies one from a recording, and stays silent until it has one.

1. Record a clip of a few seconds of clear speech. Use your own voice, or one you have permission to use.
2. Save it as `models/speech/voices/default.wav` in the install folder.
3. Put the exact words spoken in the clip in `models/speech/voices/default.txt`.

To do this during an unattended install, give `voice_clip` (the path to the recording) and `voice_words` (its words) in the [answers file](../reference/answers-file.md).

### Turn spoken replies off

```bash
local-coworker remove voice
```

This removes the Qwen3-TTS setting and sets Hermes's speech provider back to its default, `edge`, which is an online service. Its files stay in the install folder.

## Voice typing

### Choose a recogniser

| Recogniser | Option | Size | Languages |
|---|---|---|---|
| NVIDIA Nemotron streaming 0.6B | `nemotron` (default) | 730 MB | English only. Punctuated; about 2 seconds per sentence on a CPU |
| Whisper base | `whisper-base` | 150 MB | Many |
| Whisper small | `whisper-small` | 500 MB | Many, more accurate |
| Whisper medium | `whisper-medium` | 1.5 GB | Many; slow without a spare GPU |
| Whisper large-v3 turbo | `whisper-large-v3-turbo` | 1.6 GB | Many, the most accurate here; wants 6 GB of free memory |

```bash
local-coworker add listen                          # Nemotron
local-coworker add listen --asr whisper-small      # or a Whisper model
```

Voice typing needs a microphone and PortAudio. On Ubuntu: `sudo apt install libportaudio2 alsa-utils`. Local Coworker warns if it finds no recording tool.

On the test host, Nemotron transcribed an eight-second clip in about two seconds.

### Use it

In the chat:

```text
/voice on
```

What you say becomes the message, so it can also steer the browser and the desktop.

### Fix words it gets wrong

With Nemotron, what you say is tidied before it becomes the message: spacing, capitals, and your own word list. Put one rule per line in `voice-dictionary.txt` in the install folder:

```text
# heard => written
hermes agent => Hermes Agent
desk dive => DeskDive
```

Matching ignores case and replaces only whole words. The Whisper recognisers run through Hermes's own speech-to-text and do not read this list.

The Nemotron transcriber can also turn spoken commands into punctuation and layout, such as "new line", "new paragraph", "comma" and "question mark", when it is run with `--commands`.

## What was tested

A sentence spoken by Local Coworker's speech engine came back from voice typing word for word, and a recording of a person came back as punctuated text. Voice typing from a live microphone (`/voice on` in the chat) and the spoken-replies stage as Local Coworker runs it have not been exercised.
