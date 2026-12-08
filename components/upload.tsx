"use client";

import Link from "next/link";
import { useQueryClient } from "@tanstack/react-query";
import { CloudUpload, FileAudio2, Upload, X } from "lucide-react";
import { useRef, useState, type FormEvent } from "react";
import { uploadFile, type Capability, type Entry, type User } from "@/lib/api";
import { Button } from "./ui/button";

export function LanguageSelect({ languages, value, onChange, auto = true }: {
  languages: Record<string, string>; value: string; onChange: (value: string) => void; auto?: boolean;
}) {
  return <select value={value} onChange={(event) => onChange(event.target.value)}>
    {auto && <option value="auto">Detect automatically</option>}
    {Object.entries(languages).map(([code, name]) => <option key={code} value={code}>{name}</option>)}
  </select>;
}

export function UploadPanel({ cap, languages, user }: { cap?: Capability; languages: Record<string, string>; user: User }) {
  const query = useQueryClient();
  const chooser = useRef<HTMLInputElement>(null);
  const abort = useRef<AbortController | null>(null);
  const [files, setFiles] = useState<File[]>([]);
  const [language, setLanguage] = useState("auto");
  const [denoise, setDenoise] = useState(false);
  const [retain, setRetain] = useState(user.keep_audio);
  const [speakers, setSpeakers] = useState(false);
  const [drag, setDrag] = useState(false);
  const [pending, setPending] = useState(false);
  const [progress, setProgress] = useState(0);
  const [results, setResults] = useState<{ file: string; record?: Entry; error?: string }[]>([]);
  const [error, setError] = useState("");
  const max = cap?.max_bytes ?? 250 * 1024 * 1024;
  function choose(selected: FileList | null) {
    if (!selected || pending) return;
    const next = Array.from(selected);
    if (next.some((file) => file.size > max)) {
      setError(`Each file must be at most ${Math.floor(max / 1024 / 1024)} MB.`);
      return;
    }
    if (files.length + next.length > 20) { setError("Choose up to 20 files per batch."); return; }
    setError(""); setFiles((previous) => [...previous, ...next]);
  }
  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!files.length || pending) return;
    const controller = new AbortController();
    abort.current = controller;
    setPending(true); setProgress(0); setResults([]);
    const remaining: File[] = [];
    for (const [index, file] of files.entries()) {
      if (controller.signal.aborted) { remaining.push(file); continue; }
      const form = new FormData();
      form.set("file", file); form.set("language", language); form.set("retain", String(retain));
      form.set("denoise", String(denoise)); form.set("speakers", String(speakers));
      try {
        const record = await uploadFile(form, (percent) => setProgress((index + percent / 100) / files.length), controller.signal);
        setResults((items) => [...items, { file: file.name, record }]);
      } catch (failure) {
        remaining.push(file);
        setResults((items) => [...items, { file: file.name, error: (failure as Error).message }]);
      }
    }
    abort.current = null; setFiles(remaining); setPending(false);
    query.invalidateQueries({ queryKey: ["library"] }); query.invalidateQueries({ queryKey: ["analytics"] });
  }
  return <>
    <div className="page-heading"><div><h1>Upload audio</h1><p>Choose a recording or video to transcribe.</p></div></div>
    <form className="work-grid" onSubmit={submit}>
      <section className="card card-padding">
        <div className={"drop-zone" + (drag ? " dragging" : "")}
          onDragOver={(event) => { event.preventDefault(); setDrag(true); }}
          onDragLeave={() => setDrag(false)}
          onDrop={(event) => { event.preventDefault(); setDrag(false); choose(event.dataTransfer.files); }}>
          <span className="empty-icon"><CloudUpload size={24} /></span>
          <strong>Drop audio or video here</strong><p>WAV, MP3, M4A, FLAC, Ogg, MP4, WebM, or Matroska · up to {Math.floor(max / 1024 / 1024)} MB each</p>
          <input ref={chooser} type="file" className="sr-only" tabIndex={-1} id="recording-files" multiple
            accept=".wav,.mp3,.m4a,.flac,.ogg,.opus,.mp4,.mov,.webm,.mkv"
            onChange={(event) => { choose(event.target.files); event.target.value = ""; }} />
          <Button type="button" variant="secondary" disabled={pending} onClick={() => chooser.current?.click()}>Browse files</Button>
        </div>
        {error && <p className="inline-error" role="alert">{error}</p>}
        <ul className="file-list">{files.map((file, index) => <li key={file.name + index}>
          <FileAudio2 size={18} /><span>{file.name}</span><small>{(file.size / 1024 / 1024).toFixed(1)} MB</small>
          <Button type="button" size="icon" variant="ghost" aria-label={"Remove " + file.name} disabled={pending}
            onClick={() => setFiles((list) => list.filter((_, i) => i !== index))}><X size={17} /></Button></li>)}</ul>
        {pending && <label className="progress">Uploading files<progress max={1} value={progress} /></label>}
        {results.length > 0 && <ul className="upload-results" aria-live="polite">{results.map((item, index) =>
          <li key={item.file + index}>{item.record ? <Link className="text-link" href={"/recordings/" + item.record.id}>{item.file} · Open recording</Link> :
            <span className="inline-error">{item.file} · {item.error}</span>}</li>)}</ul>}
      </section>
      <aside className="card card-padding upload-options"><h2>Transcription settings</h2>
        <label>Spoken language<LanguageSelect languages={languages} value={language} onChange={setLanguage} /></label>
        <label className="check-line"><input type="checkbox" checked={retain} onChange={(e) => setRetain(e.target.checked)} /> Keep original for playback and subtitle preview</label>
        <details className="advanced-options"><summary>More options</summary>
          <label className="check-line"><input type="checkbox" checked={denoise} onChange={(e) => setDenoise(e.target.checked)} /> Reduce steady background noise</label>
          {cap?.diarization && <label className="check-line"><input type="checkbox" checked={speakers}
            onChange={(e) => setSpeakers(e.target.checked)} /> Separate speakers</label>}
        </details>
        <div className="submit-row"><Button disabled={!files.length || pending}><Upload size={17} /> {files.length > 1 ? "Transcribe batch" : "Transcribe"}</Button>
          {pending && <Button type="button" variant="secondary" onClick={() => abort.current?.abort()}>Cancel</Button>}</div>
      </aside>
    </form>
  </>;
}

