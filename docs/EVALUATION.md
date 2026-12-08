# SpeechSense evaluation

## Speech recognition

FLEURS supplied 36 training clips, nine validation clips and 24 held-out read-speech clips. The test set contains eight clips per language and 264.14 seconds in total. These are smoke-scale experiments on public audio. Scores for a language outside this table remain unmeasured. The original split policy and checkpoint licenses are documented with the reproducibility information. [Data card](MODELS_AND_DATA.md) · [Exact experiment manifest](evidence/fleurs-manifest.jsonl)

WER and CER use Unicode normalization, preserved Indic combining marks, and script-sensitive scoring. WER can exceed 100% when insertions increase the error count beyond the reference word count. Language ID is scored per monolingual clip. A correct language prediction can still yield a transcript in the wrong script.

### Expanded CPU benchmark

The expanded set contains 56 held-out clips and 660.65 seconds of audio. It includes Hindi and Bengali FLEURS read speech, natural Hinglish from the MUCS spoken tutorials, and natural Bengali–English from CoSTA. Both runs use CPU INT8, four model threads, automatic language detection, and the same decoder settings. The runs partly overlapped on a shared Windows workstation. Per-clip time includes decoding and feature preparation. [Exact sample](evidence/expanded-manifest.jsonl) · [Whisper tiny predictions](evidence/expanded-baseline.json) · [Whisper large-v3 predictions](evidence/expanded-quality.json)

| Audio | Clips | Tiny WER | Large-v3 WER | Tiny CER | Large-v3 CER | Tiny P95 | Large-v3 P95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Hindi | 16 | 115.4% | 51.6% | 101.5% | 30.9% | 7.49 s | 116.00 s |
| Bengali | 16 | 113.8% | 74.1% | 97.3% | 39.0% | 8.56 s | 34.61 s |
| Hinglish | 12 | 109.8% | 72.2% | 89.0% | 57.4% | 4.46 s | 27.64 s |
| Bengali–English | 12 | 106.9% | 78.5% | 89.0% | 54.8% | 11.42 s | 103.66 s |
| All clips | 56 | 112.0% | 67.5% | 95.2% | 43.3% | 8.81 s | 85.55 s |

Large-v3 reduced word and character error in all four groups, with the largest word-error reduction on Hindi read speech. Mixed-language word error remained above 70%. Large-v3 took 3.04 times the audio duration overall and peaked at 4,361 MiB RSS. Tiny took 0.34 times the audio duration and peaked at 309 MiB RSS. Tiny is the default for lower-latency local use. The dashboard shows both runs under Settings → Model comparison.

### Original model comparison

| Model | Language | Clips | WER | CER | Language ID |
| --- | --- | ---: | ---: | ---: | ---: |
| [Whisper tiny INT8](evidence/baseline.json) | English | 8 | 10.9% | 3.9% | 100.0% |
| [Whisper tiny INT8](evidence/baseline.json) | Hindi | 8 | 122.6% | 102.5% | 100.0% |
| [Whisper tiny INT8](evidence/baseline.json) | Bengali | 8 | 127.0% | 107.2% | 87.5% |
| [Whisper base INT8](evidence/quality-base.json) | English | 8 | 9.6% | 3.8% | 100.0% |
| [Whisper base INT8](evidence/quality-base.json) | Hindi | 8 | 105.8% | 90.5% | 100.0% |
| [Whisper base INT8](evidence/quality-base.json) | Bengali | 8 | 105.3% | 97.3% | 100.0% |
| [Whisper tiny Transformers](evidence/hf-baseline.json) | English | 8 | 10.9% | 4.1% | 100.0% |
| [Whisper tiny Transformers](evidence/hf-baseline.json) | Hindi | 8 | 335.6% | 300.8% | 100.0% |
| [Whisper tiny Transformers](evidence/hf-baseline.json) | Bengali | 8 | 168.4% | 127.3% | 100.0% |
| [Whisper tiny LoRA Transformers](evidence/adapted.json) | English | 8 | 10.9% | 4.1% | 100.0% |
| [Whisper tiny LoRA Transformers](evidence/adapted.json) | Hindi | 8 | 161.1% | 147.7% | 100.0% |
| [Whisper tiny LoRA Transformers](evidence/adapted.json) | Bengali | 8 | 269.7% | 200.5% | 100.0% |
| [Whisper tiny LoRA INT8](evidence/quantized-adapter.json) | English | 8 | 10.9% | 3.9% | 100.0% |
| [Whisper tiny LoRA INT8](evidence/quantized-adapter.json) | Hindi | 8 | 107.2% | 93.5% | 100.0% |
| [Whisper tiny LoRA INT8](evidence/quantized-adapter.json) | Bengali | 8 | 113.2% | 97.8% | 87.5% |
| [Wav2Vec2 960h](evidence/wav2vec.json) | English | 8 | 15.4% | 6.8% | — |

### Adaptation

Two CPU experiments trained the same decoder LoRA architecture for two epochs with seed 17. Learning rates 0.0002 and 0.0004 were compared on validation cross-entropy. The lower validation loss selected the included 0.0004 adapter. It trained 98,304 of 37,858,944 parameters. The Transformers comparison holds the inference stack constant. Changes in WER differ by language, and high Hindi and Bengali error rates remain a deployment blocker for accuracy-sensitive use. [Training run](evidence/training.json) · [Both trials](evidence/tuning.json)

### Runtime

These are observed per-clip CPU measurements on Windows 11, AMD Ryzen AI 7 350, four model threads and a shared host. A warm-up is excluded. Per-clip elapsed time includes local decoding and preprocessing. Peak RSS is sampled for the model process and excludes FFmpeg subprocess allocations. Timing reflects concurrent workloads and is unsuitable for capacity planning. No GPU allocation was measured.

| Model | P95 | Real-time factor | Peak RSS |
| --- | ---: | ---: | ---: |
| Whisper tiny INT8 | 5.43 s | 0.23× | 310 MiB |
| Whisper base INT8 | 15.11 s | 0.43× | 447 MiB |
| Whisper tiny Transformers | 42.32 s | 1.87× | 671 MiB |
| Whisper tiny LoRA Transformers | 46.56 s | 1.68× | 667 MiB |
| Whisper tiny LoRA INT8 | 49.85 s | 1.71× | 310 MiB |
| Wav2Vec2 960h | 1.15 s | 0.10× | 1594 MiB |

### Controlled noise

This run adds seeded white noise at 12 dB SNR to the same held-out FLEURS clips and enables spectral denoising. The comparison changes both the input noise and preprocessing, so it does not isolate the denoising effect. Room, device, accent and natural background-noise robustness require dedicated data. [Noise run](evidence/noisy.json)

| Language | Clips | WER | CER | Language ID |
| --- | ---: | ---: | ---: | ---: |
| English | 8 | 29.5% | 13.0% | 100.0% |
| Hindi | 8 | 107.7% | 92.9% | 62.5% |
| Bengali | 8 | 119.7% | 97.5% | 87.5% |

## Code-switching

Each row shows its source and condition. The constructed FLEURS stress test uses separate human recordings joined at an utterance boundary. Speakers may change at that boundary. These results cover cross-language transitions with real model inference. They do not estimate natural within-utterance code-switch performance.

| Condition | Pair | Clips | WER | CER |
| --- | --- | ---: | ---: | ---: |
| [Constructed FLEURS switches](evidence/switch-stress.json) | Hindi–English | 4 | 69.4% | 57.7% |
| [Constructed FLEURS switches](evidence/switch-stress.json) | Bengali–English | 4 | 65.3% | 56.6% |
| [MUCS technical tutorials](evidence/hinglish.json) | Hinglish | 8 | 105.0% | 86.6% |

The expanded comparison uses natural Bengali–English clips from CoSTA's public IndicVoices evaluation release. The OpenSLR importer separately supports the original MUCS archives and their Kaldi transcripts and timestamps. [CoSTA release](https://github.com/csalt-research/CoSTA) · [OpenSLR SLR104](https://openslr.org/104)

### Error analysis

The raw reports show references, hypotheses, duration bands, measured substitutions, insertions, deletions, and examples by language. Whisper tiny INT8 substituted English homophones such as “dinosaurs” and “senators.” Hindi outputs frequently used Latin or Urdu-script text despite a Hindi language label. On the Bengali baseline, one recording was labeled Persian. The Transformers LoRA run had repeated-token insertions, including repeated instances of “gaya.” Exact mixed-script match penalizes a translated or transliterated term even when it appears related to the reference. [Default predictions](evidence/baseline.json) · [Adapted predictions](evidence/adapted.json)

## Translation

M2M100 418M INT8 ran locally on aligned FLEURS test pairs. The same translations were evaluated once on the public reference transcripts and once on the corresponding Whisper tiny ASR hypotheses. Scores use SacreBLEU and chrF on the 0–100 scale. The raw artifacts include scoring signatures and sentence-level examples for reviewer inspection. Formal human assessment remains pending. [Reference input](evidence/translation-reference.json) · [ASR input](evidence/translation.json)

| Direction | Pairs | BLEU from reference | chrF from reference | BLEU from ASR | chrF from ASR |
| --- | ---: | ---: | ---: | ---: | ---: |
| Bengali to English | 8 | 26.23 | 51.98 | 2.26 | 21.30 |
| Bengali to Hindi | 4 | 18.00 | 44.25 | 0.55 | 7.97 |
| English to Bengali | 8 | 8.75 | 43.22 | 5.07 | 42.23 |
| English to Hindi | 7 | 24.47 | 43.78 | 20.91 | 40.74 |
| Hindi to Bengali | 8 | 3.53 | 32.98 | 0.36 | 5.52 |
| Hindi to English | 8 | 21.70 | 57.52 | 0.60 | 16.67 |

## Verification scope

The release passed 12 Python tests and three Chromium end-to-end tests. The checks covered a licensed Hindi upload, backend sign-in, WebSocket reconnect, a browser microphone session using a licensed PCM recording, interrupted upload recovery, flagging and correcting a passage, cross-language search with a cue link, subtitle export, and mobile navigation. The live studio measures frame-to-transcript latency and inference real-time factor during a session. The file benchmark measures end-to-end processing per clip.

Diarization is optional and requires access to Community-1. DER is unmeasured in this run. Docker deployment, production TLS, and GPU performance also remain unverified on this host. [Project status](../PROJECT_STATUS.md)
