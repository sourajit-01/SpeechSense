# SpeechSense Whisper tiny decoder adapter

This LoRA adapter was trained on the SpeechSense FLEURS subset documented in the model and data card. Its base is OpenAI Whisper tiny at revision `169d4a4341b33bc18d8881c4b69c2e104e1cc0af`, whose Hugging Face checkpoint lists Apache 2.0. The adapter contains the learned decoder update parameters. Base weights are obtained from the upstream repository. [Base model](https://huggingface.co/openai/whisper-tiny) · [Apache 2.0 text](https://www.apache.org/licenses/LICENSE-2.0)

FLEURS data are attributed to Google and the FLEURS authors under CC BY 4.0. [FLEURS dataset](https://huggingface.co/datasets/google/fleurs) · [Training report](../../docs/evidence/training.json) · [Model and data card](../../docs/MODELS_AND_DATA.md)

