<div align="center">
<img src="static/img/logo-512.png" width="130" alt="Zaal logo">

# Zaal (زال) — Persian Speech-to-Text & Text-to-Speech

[Website](https://icsd.ir/zaal) · [GitHub](https://github.com/itwman/Zaal) · [🇮🇷 مستندات فارسی](README.fa.md) · [🎓 آموزش کامل](TUTORIAL.fa.md)

</div>

**Zaal** is a free, open-source Django web app that runs entirely on your own machine:

* **Speech → text:** transcribe Persian voice notes, audio and video to text, Word (.docx) and SRT subtitles.
* **Text → speech:** read Persian text aloud (MP3), with correct pronunciation of numbers, dates, times, units and the unwritten **ezafe**.

No cloud APIs; nothing leaves your computer. Internet is needed once, to download models from the admin panel (resumable, SHA-256 verified, offline zip import supported).

## What's new in v2

* **Model manager in the admin panel:** resumable downloads, checksum verification, three sources (hf-mirror.com, huggingface.co, or your own mirror server), offline install from zip.
* **Hardware detection** (light / medium / strong) and per-system recommendations.
* **Models picked by measurement, not guesswork** — see below.
* **Persian TTS** with Zaal's own pronunciation layer (text normalisation, neural ezafe detection, homograph disambiguation).
* Everything is configured from the admin panel — no environment variables or `.env`.
* Fixed a v1 bug where PyAV's padded frame buffers injected garbage samples into Vosk's input for mp3/m4a files.

## Benchmarks

Measured by us on a 2-core Xeon, 8 GB RAM, no GPU (i.e. a *weak* machine), int8. Test data: 20 FLEURS-fa sentences (~6 min, formal) and 40 Common Voice 13 fa clips (~3 min, colloquial). WER/CER in %, CER ignores spaces; RTF 0.5 = one minute of audio in 30 s.

| Model | FLEURS WER / CER | Common Voice WER / CER | RTF (2 cores) | RAM | In Zaal |
|---|---|---|---|---|---|
| **Whisper turbo Persian** (Gholizadeh, CT2 int8) | **14.1 / 7.4** | **19.8 / 3.6** | 0.53 | 2.2 GB | ✅ default |
| Whisper large-v3-turbo (original) | 19.7 / 7.3 | 36.6 / 12.8 | 0.57 | 3.2 GB | ✅ fallback |
| Vosk fa small | 21.8 / 11.8 | 21.8 / 6.9 | **0.08** | **0.3 GB** | ✅ very weak PCs |
| Whisper large-v3 (original) | 21.8 / 7.5 | — | 1.24 | 5.8 GB | ❌ |
| Whisper medium | 35.4 / 12.5 | — | 0.77 | 3.1 GB | ❌ |
| Whisper small | 57.6 / 18.1 | — | 0.32 | 1.6 GB | ❌ |

Caveat: Vosk and the Persian fine-tune may have seen Common Voice during training; FLEURS is the fairer column. TTS (Piper) runs 13–17× faster than real time on the same machine; Zaal's text normalisation lowered round-trip CER for 4 of the 5 voices tested (details in the Persian README).

## Quick start (Windows PowerShell)

```powershell
python -m venv venv
venv\Scripts\Activate.ps1
pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Open http://127.0.0.1:8000/admin → **AI models → "Download recommended models for this system"**, then use http://127.0.0.1:8000.

CLI alternatives: `python manage.py zaal_models list | download --recommended | verify | export | import`.

Evaluate on your own recordings (audio files + same-name `.txt` references):

```powershell
python manage.py benchmark D:\testset
```

## Licences

Zaal's code: see [LICENSE](LICENSE). Each model carries its own licence, shown in the admin panel.

Models: Whisper (MIT), Vosk fa (Apache-2.0), Piper voices (CC0 data / MIT), ezafe model (licence not stated; base model Apache-2.0), homograph lexicon from HomoRich (CC0). Libraries: **piper-tts and eSpeak-ng are GPL-3.0**.
