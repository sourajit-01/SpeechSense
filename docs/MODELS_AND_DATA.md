# Model and dataset documentation

## Model card

| Artifact | Use | Source terms |
| --- | --- | --- |
| OpenAI Whisper tiny through CTranslate2 | Default multilingual ASR and language ID. Local CPU INT8, output punctuation and timestamps. | The official Whisper repository uses MIT. The Hugging Face Transformers checkpoint lists Apache 2.0. Systran's CTranslate2 conversion lists MIT. [Whisper repository](https://github.com/openai/whisper) · [Transformers checkpoint](https://huggingface.co/openai/whisper-tiny) · [Systran conversion](https://huggingface.co/Systran/faster-whisper-tiny) |
| OpenAI Whisper base through CTranslate2 | Secondary CPU ASR comparison. Set the ASR model to the corresponding Hub identifier to try this checkpoint. | Systran conversion is MIT, pinned at `ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66`. [Systran Whisper base](https://huggingface.co/Systran/faster-whisper-base) |
| OpenAI Whisper large-v3 through CTranslate2 | Expanded batch comparison using CPU INT8. | Systran conversion is MIT, pinned at `edaa852ec7e145841d8ffdb056a99866b5f0a478`. [Systran Whisper large-v3](https://huggingface.co/Systran/faster-whisper-large-v3) |
| SpeechSense Whisper tiny decoder LoRA | Research candidate adapted on a small FLEURS subset. The tracked adapter contains no raw audio. | Base at `169d4a4341b33bc18d8881c4b69c2e104e1cc0af`. Preserve attribution and the applicable base and data terms when redistributing. [Pinned base](https://huggingface.co/openai/whisper-tiny/tree/169d4a4341b33bc18d8881c4b69c2e104e1cc0af) |
| Meta Wav2Vec2 Base 960h | English-only research comparator. CTC decode without equivalent punctuation or language ID. | Apache 2.0. [Model card](https://huggingface.co/facebook/wav2vec2-base-960h) |
| Meta M2M100 418M INT8 | Local sentence-level neural translation conditioned on the transcript's source language. Target availability follows the checkpoint vocabulary. | MIT. Weight conversion by myDubber is pinned at `71ff251591f41fa743595db5577a144460d77296`. [Meta base](https://huggingface.co/facebook/m2m100_418M) · [INT8 model](https://huggingface.co/mydubber-org/m2m100-418M-ct2-int8) |
| Multilingual E5-small | Local search over transcript cues, including queries in another language. | MIT base. Xenova's ONNX conversion is pinned at `761b726dd34fb83930e26aab4e9ac3899aa1fa78`. [Base model](https://huggingface.co/intfloat/multilingual-e5-small) · [ONNX conversion](https://huggingface.co/Xenova/multilingual-e5-small) |
| pyannote Community-1 | Optional diarization with anonymous speaker tracks. Hugging Face access conditions and installation are required. | CC BY 4.0 model terms. [Model card](https://huggingface.co/pyannote/speaker-diarization-community-1) |

Measuring language identification and word accuracy separately matters because a correct language label can accompany a poor transcript. Whisper may repeat text, pick an unexpected script, alter names, or miss words in noisy or code-switched recordings. Model language scores are uncalibrated. Only evaluated languages and conditions have measured results in this release. The application exposes additional model language hints for experimentation. See [evaluation](EVALUATION.md).

## Data card

FLEURS is public multilingual read speech. The reproducible acquisition uses Google FLEURS release `e8902c08388808c03401f633b045795dfca3bfa4`. For each selected language and official split it takes a bounded number of eligible unique sentence IDs in archive order. The subset is deterministic, small, and sensitive to the speakers and utterances present in that portion of the archive. Attribution remains with Google and the FLEURS authors under CC BY 4.0. [Dataset](https://huggingface.co/datasets/google/fleurs) · [Dataset paper](https://arxiv.org/abs/2205.12446)

The dataset authors describe disjoint test speakers. This subset inherits the original split policy. The public release omits speaker IDs, so independent speaker-ID audit is unavailable for FLEURS. The manifest format accepts speaker IDs for other corpora and the validator rejects speaker overlap where IDs exist. It also validates audio SHA-256 checksums and rejects identical files across splits.

| Language | Train | Validation | Test |
| --- | ---: | ---: | ---: |
| English | 12 | 3 | 8 |
| Hindi | 12 | 3 | 8 |
| Bengali | 12 | 3 | 8 |
| Total | 36 | 9 | 24 |

Each manifest row contains a clip ID, language, transcript, recorded duration, original split, optional speaker ID, license, source and revision, source archive URL, and checksum. Aggregate WER and CER use NFKC case-folding, case and punctuation normalization, and retain Indic letters and combining marks. No transliteration is applied in the primary metrics.

MUCS 2021 Subtask 2 provides Hindi–English and Bengali–English instructional recordings and annotations. The accompanying data are attributed to the challenge organizers under CC BY-SA 4.0. The natural Hinglish run used eight clips from the community conversion of the official test split. Its reference-derived report and manifest retain the upstream CC BY-SA 4.0 terms. [OpenSLR SLR104](https://openslr.org/104) · [Challenge paper](https://www.isca-archive.org/interspeech_2021/diwan21_interspeech.pdf) · [Hosted conversion](https://huggingface.co/datasets/dianavdavidson/MUCS-Hinglish)

The expanded test set uses 16 Hindi and 16 Bengali FLEURS clips, 12 natural MUCS Hinglish clips, and 12 natural Bengali–English clips from CoSTA's public IndicVoices evaluation subset. CoSTA selection uses a fixed seed, one clip per recording session, and references containing Bengali script and at least two Latin-script words. This subset is held out of SpeechSense fine-tuning. [CoSTA paper](https://aclanthology.org/2025.coling-main.618/) · [CoSTA release](https://github.com/csalt-research/CoSTA) · [IndicVoices](https://huggingface.co/datasets/ai4bharat/IndicVoices)

Translation references are aligned by FLEURS sentence ID across languages. The evaluation can compare translation from reference text and from real ASR hypotheses.

All model evaluation and training in this repository uses public recordings. Uploaded customer recordings stay outside training, evaluation, experiment tracking and dataset version control.

