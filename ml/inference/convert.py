"""Merge Whisper LoRA and convert an immutable deployment directory to CTranslate2."""
import argparse
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from ml.configs.models import WHISPER, WHISPER_REVISION

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default=WHISPER)
    parser.add_argument("--adapter", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--quantization", default="int8", choices=("int8", "float32", "float16"))
    args = parser.parse_args()
    if args.out.exists():
        parser.error("Choose a new output directory.")
    from ctranslate2.converters import TransformersConverter
    from peft import PeftModel
    from transformers import WhisperForConditionalGeneration, WhisperProcessor
    from ml.inference.registry import inventory

    args.out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=args.out.parent, prefix=".convert-") as folder:
        local = Path(folder) / "hf"
        converted = Path(folder) / "ct2"
        revision = WHISPER_REVISION if args.base == WHISPER else None
        processor = WhisperProcessor.from_pretrained(args.base, revision=revision)
        model = WhisperForConditionalGeneration.from_pretrained(args.base, revision=revision, use_safetensors=True)
        merged = PeftModel.from_pretrained(model, args.adapter).merge_and_unload()
        merged.save_pretrained(local, safe_serialization=True)
        processor.save_pretrained(local)
        TransformersConverter(str(local), copy_files=["tokenizer.json", "preprocessor_config.json"],
                              low_cpu_mem_usage=True).convert(str(converted), quantization=args.quantization)
        inventory(converted)
        shutil.move(str(converted), str(args.out))
    print(str(args.out))

if __name__ == "__main__":
    main()

