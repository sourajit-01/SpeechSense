export type User = { email: string; keep_audio: boolean };
export type Capability = { languages: Record<string, string>; translation: boolean; diarization: boolean;
  semantic_search: boolean;
  translation_languages: Record<string, string>;
  retention_days: number; max_bytes: number; max_seconds: number; live: string };
export type Segment = { id: number; start: number; end: number; text: string;
  speaker: string | null; language?: string | null; avg_logprob?: number | null; reviewed?: boolean;
  review_issues?: ("unexpected_script" | "repetition" | "low_confidence")[] };
export type SemanticResults = { items: { recording_id: string; title: string; segment_id: number;
  start: number; end: number; text: string; language: string | null }[] };
export type Turn = { start: number; end: number; speaker: string };
export type Result = { segments: Segment[]; speakers: Turn[]; duration: number; language: string | null;
  language_probability: number | null; latency: number; rtf: number | null; model: string };
export type Entry = { id: string; title: string; status: string; created: string; duration: number | null;
  language: string | null; error: string | null; revision: number; media_type: string; has_media: boolean;
  keep_audio: boolean; result?: Result | null; translations?: Record<string, Segment[]> };
export type Library = { items: Entry[]; total: number };
export type Analytics = { total: number; states: Record<string, number>; languages: Record<string, number>; duration: number };
export type Extracted = { start: number; text: string };
export type Analysis = { method: string; summary: Extracted[]; keywords: string[]; actions: Extracted[] };
export type Metrics = { utterances: number; wer: number; cer: number; lid_accuracy: number | null; p95_seconds: number; rtf: number };
export type Benchmark = { model: string; metrics: Record<string, Metrics>; peak_process_rss_mib: number };
export type Training = { name: string; device: string; trainable_parameters: number; elapsed_seconds: number;
  history: { epoch: number; train_loss: number; validation_loss: number }[]; best_validation_loss: number };
export type Evidence = { baseline?: Benchmark; "hf-baseline"?: Benchmark; adapted?: Benchmark; wav2vec?: Benchmark;
  "quality-base"?: Benchmark; "quantized-adapter"?: Benchmark; codeswitch?: Benchmark; noisy?: Benchmark;
  "expanded-baseline"?: Benchmark; "expanded-quality"?: Benchmark;
  training?: Training; translation?: { directions: Record<string, { bleu: number; chrf: number; examples: unknown[] }> } };

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}
export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch("/api" + path, { ...init, credentials: "same-origin",
    headers: { ...(typeof init.body === "string" ? { "Content-Type": "application/json" } : {}), ...init.headers } });
  if (!response.ok) {
    let detail: unknown;
    try { detail = (await response.json()).detail; } catch {}
    let message = typeof detail === "string" ? detail : "";
    if (!message && Array.isArray(detail)) message = detail.map((e) => e.msg).join(" ");
    if (!message && detail && typeof detail === "object" && "message" in detail) message = String(detail.message);
    throw new ApiError(response.status, message || (response.status >= 500 ? "The SpeechSense API is unavailable." : response.statusText));
  }
  return response.status === 204 ? undefined as T : await response.json() as T;
}
export function uploadFile(options: FormData, progress: (value: number) => void, signal: AbortSignal): Promise<Entry> {
  return new Promise((resolve, reject) => {
    const req = new XMLHttpRequest();
    req.open("POST", "/api/recordings/upload");
    const abort = () => req.abort();
    signal.addEventListener("abort", abort, { once: true });
    req.upload.onprogress = (event) => {
      if (event.lengthComputable) progress(Math.round((event.loaded / event.total) * 100));
    };
    req.onloadend = () => signal.removeEventListener("abort", abort);
    req.onload = () => {
      let body;
      try { body = JSON.parse(req.responseText); } catch { body = {}; }
      if (req.status === 202) resolve(body as Entry);
      else reject(new ApiError(req.status,
        (typeof body.detail === "string" ? body.detail : body.detail?.message) || "Upload failed. Please try again."));
    };
    req.onerror = () => reject(new Error("The upload was interrupted. Select the file again to retry."));
    req.onabort = () => reject(new Error("Upload canceled."));
    if (signal.aborted) { reject(new Error("Upload canceled.")); return; }
    req.send(options);
  });
}
export const defaultLanguages = {
  en: "English", hi: "Hindi", bn: "Bengali", ta: "Tamil", te: "Telugu", mr: "Marathi", gu: "Gujarati",
  kn: "Kannada", ml: "Malayalam", pa: "Punjabi", ur: "Urdu", es: "Spanish", fr: "French", de: "German", ja: "Japanese",
};
export const time = (seconds: number | null) => seconds === null ? "—" :
  [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60, Math.floor(seconds) % 60]
  .filter((_, i) => i || seconds >= 3600).map((part) => String(part).padStart(2, "0")).join(":");
export const pct = (value: number | null) => value === null ? "—" : (value * 100).toFixed(1) + "%";

