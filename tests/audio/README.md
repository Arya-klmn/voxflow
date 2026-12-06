# Real-speech test dataset

`jfk.wav` (English, public domain) is included. The other files are **not** included: no Indian-language
speech recordings were available when this project was built, and synthetic or invented audio would make the
results meaningless. Record them yourself, about 5 seconds each, reading the `reference` sentence from
`samples.json`:

| File | Language | Read this sentence |
|---|---|---|
| `en_sample.wav` | English | My name is Asha. I live in Hyderabad and I work on a software project. |
| `hi_sample.wav` | Hindi | मेरा नाम आशा है। मैं हैदराबाद में रहता हूँ। |
| `te_sample.wav` | Telugu | నా పేరు ఆశా. నేను హైదరాబాద్‌లో ఉంటాను. |
| `ta_sample.wav` | Tamil | என் பெயர் ஆஷா. நான் சென்னையில் வசிக்கிறேன். |
| `kn_sample.wav` | Kannada | ನನ್ನ ಹೆಸರು ಆಶಾ. ನಾನು ಬೆಂಗಳೂರಿನಲ್ಲಿ ವಾಸಿಸುತ್ತೇನೆ. |
| `ml_sample.wav` | Malayalam | എന്റെ പേര് ആശ. ഞാൻ കൊച്ചിയിലാണ് താമസിക്കുന്നത്. |
| `mixed_hi_en.wav` | Hindi + English | Hello, मेरा नाम Asha है. I work on a software project. |

Format: 16 kHz, mono, 16-bit PCM WAV. Convert any recording (phone voice memo, Audacity export) with:

```powershell
ffmpeg -i my_recording.m4a -ac 1 -ar 16000 -sample_fmt s16 tests\audio\te_sample.wav
```

Run the real-model tests (PowerShell):

```powershell
$env:RUN_REAL_MODEL_TESTS = "1"
python -m pytest tests\real -s -v
```

For every file present, the test prints the transcript, decode time and **character error rate (CER)** against
the reference, with and without the vocabulary hints, so you can see whether proper-noun hints help. Missing
files are skipped, never faked. The pass condition is deliberately lenient (any expected keyword appears);
the CER figure is the real accuracy measure.
