"""Run multilingual E5-small locally with the published ONNX quantization."""
from functools import lru_cache
import os
from pathlib import Path

import numpy as np

EMBEDDING_REPO = "Xenova/multilingual-e5-small"
EMBEDDING_REVISION = "761b726dd34fb83930e26aab4e9ac3899aa1fa78"
DIMENSIONS = 384
FILES = ("tokenizer.json", "onnx/model_quantized.onnx")

def model_identifier() -> str:
    return os.getenv("SPEECH_EMBEDDING_MODEL", EMBEDDING_REPO)

def model_fingerprint() -> str:
    key = model_identifier()
    local = Path(key)
    if local.is_dir():
        return key + ":" + ":".join(str((local / file).stat().st_mtime_ns) for file in FILES)
    return f"{key}@{EMBEDDING_REVISION}" if key == EMBEDDING_REPO else key

@lru_cache(maxsize=1)
def encoder(identifier):
    import onnxruntime as ort
    from tokenizers import Tokenizer

    local = Path(identifier)
    if not local.is_dir():
        from huggingface_hub import snapshot_download
        local = Path(snapshot_download(
            identifier, revision=EMBEDDING_REVISION if identifier == EMBEDDING_REPO else None,
            allow_patterns=list(FILES), local_files_only=os.getenv("SPEECH_OFFLINE") == "1"))
    tokenizer = Tokenizer.from_file(str(local / FILES[0]))
    tokenizer.enable_truncation(max_length=512)
    pad = tokenizer.token_to_id("<pad>")
    tokenizer.enable_padding(pad_id=pad, pad_token="<pad>")
    options = ort.SessionOptions()
    options.intra_op_num_threads = int(os.getenv("SPEECH_SEARCH_THREADS", "2"))
    session = ort.InferenceSession(str(local / FILES[1]), sess_options=options,
                                   providers=["CPUExecutionProvider"])
    return tokenizer, session

def embed(texts: list[str], prefix: str) -> np.ndarray:
    tokenizer, session = encoder(model_identifier())
    names = {entry.name for entry in session.get_inputs()}
    results = []
    for index in range(0, len(texts), 16):
        encoded = tokenizer.encode_batch([f"{prefix}: {text}" for text in texts[index:index + 16]])
        ids = np.asarray([item.ids for item in encoded], dtype=np.int64)
        mask = np.asarray([item.attention_mask for item in encoded], dtype=np.int64)
        values = {"input_ids": ids, "attention_mask": mask, "token_type_ids": np.zeros_like(ids)}
        output = session.run(["last_hidden_state"], {key: values[key] for key in names})[0]
        pooled = (output * mask[:, :, None]).sum(axis=1) / np.maximum(mask.sum(axis=1, keepdims=True), 1)
        pooled /= np.maximum(np.linalg.norm(pooled, axis=1, keepdims=True), 1e-12)
        results.append(pooled.astype(np.float32))
    return np.concatenate(results) if results else np.empty((0, DIMENSIONS), dtype=np.float32)

