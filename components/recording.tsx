"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AudioLines, Captions, Download, FileText, Flag, Languages, LoaderCircle, RotateCcw, Save, Trash2, Users } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, time, type Analysis, type Capability, type Entry, type Segment, type Turn } from "@/lib/api";
import { LanguageSelect } from "./upload";
import { Button } from "./ui/button";

const panels = [
  ["Transcript", FileText], ["Translation", Languages], ["Subtitles", Captions],
] as const;
type Panel = typeof panels[number][0] | "Speakers" | "Analysis";
const formats = ["srt", "vtt", "txt", "json", "csv"];
const reviewNames = { unexpected_script: "Unexpected script", repetition: "Repeated words", low_confidence: "Unclear speech" };

function Playback({ entry, active, media, setClock, onMediaReady }: {
  entry: Entry; active?: Segment; media: { current: HTMLMediaElement | null };
  setClock: (value: number) => void; onMediaReady: () => void;
}) {
  const wave = useRef<HTMLDivElement>(null);
  const [error, setError] = useState("");
  const [rate, setRate] = useState("1");
  const isVideo = entry.media_type?.startsWith("video/");
  const src = "/api/recordings/" + entry.id + "/media";
  useEffect(() => {
    if (!entry.has_media || !wave.current || !media.current) return;
    let cancelled = false;
    let destroy: (() => void) | undefined;
    const host = wave.current;
    const player = media.current;
    import("wavesurfer.js").then(({ default: WaveSurfer }) => {
      if (cancelled) return;
      const instance = WaveSurfer.create({ container: host, media: player, height: 66, normalize: true,
        waveColor: "#55515f", progressColor: "#b299f5", cursorColor: "#d9f493", barWidth: 2, barGap: 2,
        url: player.src, fetchParams: { credentials: "same-origin" } });
      instance.on("error", () => { if (!cancelled) setError("Waveform unavailable for this file. Try the media player."); });
      destroy = () => instance.destroy();
    }).catch(() => { if (!cancelled) setError("Waveform unavailable."); });
    return () => { cancelled = true; destroy?.(); };
  }, [entry.has_media, media, src]);
  if (!entry.has_media) return <div className="media-unavailable"><AudioLines size={19} /> Original audio has not been retained.</div>;
  return <div className="playback">
    {isVideo ? <div className="video-frame">
      <video ref={(node) => { media.current = node; }} controls playsInline preload="metadata" src={src}
        onLoadedMetadata={onMediaReady} onTimeUpdate={(event) => setClock(event.currentTarget.currentTime)} />
      {active && <div className="video-caption" aria-hidden="true">{active.text}</div>}
    </div> : <audio ref={(node) => { media.current = node; }} controls preload="metadata" src={src}
      onLoadedMetadata={onMediaReady} onTimeUpdate={(event) => setClock(event.currentTarget.currentTime)} />}
    <div ref={wave} aria-hidden="true" className="waveform" />
    <label className="rate-control">Playback speed<select value={rate} onChange={(event) => {
      setRate(event.target.value); if (media.current) media.current.playbackRate = Number(event.target.value);
    }}><option value=".75">0.75×</option><option value="1">1×</option><option value="1.25">1.25×</option><option value="1.5">1.5×</option><option value="2">2×</option></select></label>
    {error && <p className="small">{error}</p>}
  </div>;
}

function timelineFrom(cues: Segment[]): Turn[] {
  return cues.filter((cue) => cue.speaker).map((cue) => ({ start: cue.start, end: cue.end, speaker: cue.speaker! }));
}

function SpeakerTimeline({ turns, duration, seek }: { turns: Turn[]; duration: number; seek: (value: number) => void }) {
  const speakers = Array.from(new Set(turns.map((t) => t.speaker)));
  const colors = ["#8b74ff", "#22b9d2", "#45c887", "#de9e49", "#ec78b4"];
  if (!speakers.length) return <div className="library-empty"><Users size={22} /><strong>No speaker tracks</strong>
    <p>Enable diarization on upload, or assign speaker labels in the transcript.</p></div>;
  return <div className="tracks">{speakers.map((speaker, index) => {
    const local = turns.filter((t) => t.speaker === speaker).sort((a, b) => a.start - b.start);
    let last = 0, total = 0;
    for (const turn of local) { total += Math.max(0, turn.end - Math.max(turn.start, last)); last = Math.max(last, turn.end); }
    const color = colors[index % colors.length];
    return <div className="speaker-track" key={speaker}><div><span style={{ background: color }} />{speaker}<small>{total.toFixed(1)} s</small></div>
      <div className="track-line">{local.map((turn, idx) =>
        <button key={idx} className="track-segment" style={{ background: color, left: (turn.start / duration * 100) + "%",
          width: (Math.min(duration - turn.start, turn.end - turn.start) / duration * 100) + "%" }}
          onClick={() => seek(turn.start)} aria-label={speaker + " at " + time(turn.start)} title={time(turn.start)} />)}</div>
    </div>;
  })}</div>;
}

function Transcript({ entry, cap, languages }: { entry: Entry; cap?: Capability; languages: Record<string, string> }) {
  const result = entry.result!;
  const query = useQueryClient();
  const router = useRouter();
  const [panel, setPanel] = useState<Panel>("Transcript");
  const [clock, setClock] = useState(-1);
  const [draft, setDraft] = useState(result.segments);
  const [target, setTarget] = useState(entry.language === "en" ? "hi" : "en");
  const [width, setWidth] = useState(42);
  const [pending, setPending] = useState(false);
  const [message, setMessage] = useState("");
  const [confirm, setConfirm] = useState(false);
  const [edit, setEdit] = useState(false);
  const draftRevision = useRef(entry.revision);
  const media = useRef<HTMLMediaElement>(null);
  const pendingSeek = useRef<{ value: number; play: boolean } | null>(null);
  const translated = entry.translations?.[target];
  const cues = edit ? draft : result.segments;
  const flagged = result.segments.filter((s) => s.review_issues?.length);
  const cue = (panel === "Translation" && translated ? translated : cues).find((s) => clock >= s.start && clock < s.end);
  const analysis = useQuery({ queryKey: ["analysis", entry.id, entry.revision], enabled: panel === "Analysis",
    queryFn: () => api<Analysis>("/recordings/" + entry.id + "/analysis") });
  const base = "/recordings/" + entry.id;
  const duration = entry.duration ?? 0;

  const seek = useCallback((value: number, play = false) => {
    setClock(value);
    const player = media.current;
    if (!player || player.readyState < HTMLMediaElement.HAVE_METADATA) {
      pendingSeek.current = { value, play };
      return;
    }
    pendingSeek.current = null;
    player.currentTime = value;
    if (play) void player.play().catch(() => {});
  }, []);
  function applyPendingSeek() {
    const target = pendingSeek.current;
    if (target) seek(target.value, target.play);
  }
  const jump = useCallback((segment: Segment, play = false) => {
    setPanel("Transcript");
    seek(segment.start, play);
    requestAnimationFrame(() => document.getElementById("segment-" + segment.id)?.scrollIntoView({ block: "nearest" }));
  }, [seek]);

  useEffect(() => {
    function followLink() {
      const match = window.location.hash.match(/^#cue-(\d+)$/);
      const segment = match && result.segments.find((item) => item.id === Number(match[1]));
      if (segment) jump(segment);
    }
    followLink();
    window.addEventListener("hashchange", followLink);
    return () => window.removeEventListener("hashchange", followLink);
  }, [jump, result.segments]);

  function beginEdit(id?: number) {
    setDraft(result.segments);
    draftRevision.current = entry.revision;
    setEdit(true);
    if (id !== undefined) requestAnimationFrame(() => document.getElementById("cue-" + id)?.focus());
  }
  function change(id: number, fields: Partial<Segment>) {
    setDraft((list) => list.map((item) => item.id === id ? { ...item, ...fields } : item));
  }
  async function act(operation: () => Promise<void>) {
    setPending(true); setMessage("");
    try { await operation(); } catch (error) { setMessage((error as Error).message); }
    finally { setPending(false); }
  }
  async function save(segments: Segment[], revision: number, message: string) {
    await act(async () => {
      const saved = await api<Entry>(base + "/segments", { method: "PATCH",
        body: JSON.stringify({ revision, segments }) });
      query.setQueryData(["entry", entry.id], saved);
      query.invalidateQueries({ queryKey: ["library"] });
      query.invalidateQueries({ queryKey: ["meaning"] });
      query.invalidateQueries({ queryKey: ["exact"] });
      setEdit(false); setMessage(message);
    });
  }
  function markReviewed(id: number) {
    void save(result.segments.map((s) => s.id === id ? { ...s, reviewed: true } : s),
      entry.revision, "Passage reviewed.");
  }
  async function translate() {
    await act(async () => {
      const updates = await api<Record<string, Segment[]>>(base + "/translations", {
        method: "POST", body: JSON.stringify({ target }),
      });
      query.setQueryData<Entry>(["entry", entry.id], (old) => old ? { ...old, translations: { ...old.translations, ...updates } } : old);
    });
  }
  async function remove() {
    await act(async () => {
      await api(base, { method: "DELETE" });
      query.invalidateQueries({ queryKey: ["library"] }); query.invalidateQueries({ queryKey: ["analytics"] });
      query.invalidateQueries({ queryKey: ["meaning"] }); query.invalidateQueries({ queryKey: ["exact"] });
      router.push("/recordings");
    });
  }
  function exportLinks(language = "") {
    return <details className="export-menu"><summary>Export</summary><div className="exports" aria-label="Download formats">{formats.map((format) =>
      <Button asChild size="small" variant="secondary" key={format}><a href={`/api${base}/export/${format}?width=${width}&lang=${language}`}>
        <Download size={15} /> {format.toUpperCase()}</a></Button>)}</div></details>;
  }
  function reviewPrompt() {
    return <div className="review-strip"><strong><Flag size={16} /> {flagged.length} {flagged.length === 1 ? "passage" : "passages"} to review</strong>
      <Button variant="secondary" size="small" onClick={() => jump(flagged[0])}>Go to first flag</Button></div>;
  }
  return <>
    <div className="page-heading"><div><Link className="text-link small" href="/recordings">Recordings</Link><h1>{entry.title}</h1>
      <p>{time(duration)} · {entry.language ? languages[entry.language] ?? entry.language : "Language undetermined"}</p>
    </div><Button variant="secondary" onClick={() => setConfirm((show) => !show)}><Trash2 size={16} /> Delete recording</Button></div>
    {confirm && <section className="card card-padding confirm"><p>Delete this recording, its transcript, and all translations?</p>
      <Button variant="danger" disabled={pending} onClick={remove}>Delete permanently</Button>
      <Button variant="ghost" onClick={() => setConfirm(false)}>Cancel</Button></section>}
    <section className="card editor">
      <Playback entry={entry} active={cue} media={media} setClock={setClock} onMediaReady={applyPendingSeek} />
      <div className="tabs" aria-label="Recording tools">{panels.map(([name, Icon]) =>
        <button key={name} className={name === panel ? "active" : ""} aria-pressed={name === panel} onClick={() => {
          setPanel(name); setMessage("");
        }}><Icon size={17} /> {name}</button>)}
        <div className="editor-options"><select aria-label="More recording tools"
          value={panel === "Speakers" || panel === "Analysis" ? panel : ""}
          onChange={(event) => { if (event.target.value) setPanel(event.target.value as Panel); }}>
          <option value="" disabled>More tools</option><option value="Speakers">Speakers</option>
          <option value="Analysis">Analysis</option></select></div>
      </div>
      {message && <p role="status" className="editor-notice">{message}</p>}
      {(panel === "Transcript" || panel === "Subtitles") && <div className="card-padding editor-panel">
        <div className="section-header"><div><h2>{panel === "Subtitles" ? "Subtitle cues" : "Original transcript"}</h2>
          <p>{cues.length ? cues.length + " timestamped segments" : "No speech segments detected."}</p></div>
          <div className="editor-actions">{edit ? <><Button variant="secondary" size="small" onClick={() => {
            setDraft(result.segments); setEdit(false);
          }}>Cancel editing</Button><Button size="small" disabled={pending} onClick={() => save(draft, draftRevision.current, "Transcript saved.")}><Save size={15} /> Save changes</Button></> :
            <Button size="small" variant="secondary" onClick={() => beginEdit()}>Edit {panel === "Subtitles" ? "cues" : "transcript"}</Button>}</div></div>
        {panel === "Transcript" && !edit && flagged.length > 0 && reviewPrompt()}
        {panel === "Subtitles" && <div className="section-header cue-options"><label>Characters per exported line
          <input type="number" min={16} max={100} value={width} onChange={(e) => setWidth(Math.max(16, Math.min(100, Number(e.target.value))))} /></label>
          {exportLinks()}</div>}
        <div className="cues">{cues.map((s) => <div key={s.id} id={"segment-" + s.id} className={"cue" + (cue?.id === s.id ? " selected-cue" : "")}>
          <button className="cue-time" onClick={() => seek(s.start)} aria-label={"Seek to " + time(s.start)}>{time(s.start)}</button>
          <div>{edit ? <>
            <div className="cue-fields">
              <label>Start (s)<input type="number" min={0} step=".001" value={s.start}
                onChange={(e) => change(s.id, { start: Number(e.target.value) })} /></label>
              <label>End (s)<input type="number" min={0} step=".001" value={s.end}
                onChange={(e) => change(s.id, { end: Number(e.target.value) })} /></label>
              <label>Speaker<input value={s.speaker ?? ""} maxLength={80} placeholder="Speaker label" onChange={(e) => change(s.id, { speaker: e.target.value })} /></label>
            </div>
            <label className="sr-only" htmlFor={`cue-${s.id}`}>Segment {s.id} text</label>
            <textarea id={`cue-${s.id}`} value={s.text} maxLength={4000} onChange={(e) => change(s.id, { text: e.target.value, reviewed: false })} />
          </> : <>{s.speaker && <strong className="speaker-label">{s.speaker}</strong>}<p>{s.text}</p>
            {!!s.review_issues?.length && <div className="review-actions">
              <button type="button" className="review-flag" onClick={() => jump(s, entry.has_media)}
                title={entry.has_media ? "Replay this passage" : "Go to this passage"}>
                <Flag size={13} /> {s.review_issues.map((reason) => reviewNames[reason]).join(" · ")}
              </button><button type="button" onClick={() => beginEdit(s.id)}>Correct passage</button>
              <button type="button" disabled={pending} onClick={() => markReviewed(s.id)}>Mark reviewed</button>
            </div>}</>}</div>
          {edit && <Button variant="ghost" size="icon" aria-label={"Remove segment " + s.id}
            onClick={() => setDraft((items) => items.filter((item) => item.id !== s.id))}><Trash2 size={15} /></Button>}
        </div>)}</div>
        {edit && <Button variant="secondary" size="small" onClick={() => {
          const last = draft.at(-1)?.end ?? 0;
          const unused = Math.max(0, ...draft.map((row) => row.id), ...result.segments.map((row) => row.id)) + 1;
          if (last >= duration) { setMessage("Adjust the final cue to make room for a new segment."); return; }
          setDraft((list) => [...list, { id: unused, start: last, end: Math.min(last + 2, duration), text: "", speaker: null }]);
        }}>Add segment</Button>}
        {panel === "Transcript" && !edit && exportLinks()}
      </div>}
      {panel === "Translation" && <div className="card-padding editor-panel">
        <div className="section-header"><div><h2>Translate transcript</h2><p>Generated text is displayed alongside the original.</p></div>
          <label>Target language<LanguageSelect languages={cap?.translation_languages ?? languages} value={target} onChange={setTarget} auto={false} /></label>
          <Button disabled={pending || !cap?.translation || !result.segments.length} onClick={translate}>{pending ? "Translating…" : "Translate"}</Button></div>
        {flagged.length > 0 && reviewPrompt()}
        {!cap?.translation && <p className="small">Local translation is disabled on this installation.</p>}
        {translated && <><div className="translation-head"><strong>Original</strong><strong>Generated · {languages[target]}</strong></div>
          {result.segments.map((s, index) => <div className="translation-line" key={s.id}><p>{s.text}</p><p>{translated[index]?.text}</p></div>)}
          {exportLinks(target)}</>}
      </div>}
      {panel === "Speakers" && <div className="card-padding editor-panel"><h2>Speaker timeline</h2>
        <p>Speaker labels apply only to this recording. Overlapping turns appear on separate tracks.</p>
        <SpeakerTimeline seek={seek} duration={Math.max(.001, duration)}
          turns={result.speakers.length ? result.speakers : timelineFrom(result.segments)} /></div>}
      {panel === "Analysis" && <div className="card-padding editor-panel"><h2>Transcript analysis</h2>
        {analysis.isPending && <p>Analyzing transcript…</p>}{analysis.error && <p role="alert">{analysis.error.message}</p>}
        {analysis.data && <><p>{analysis.data.method}</p><div className="about-grid analysis-grid">
          <section><h3>Extractive summary</h3>{analysis.data.summary.length ? analysis.data.summary.map((item, index) =>
            <p key={index}><button className="cue-time" onClick={() => seek(item.start)}>{time(item.start)}</button> {item.text}</p>) : <p>No summary available.</p>}</section>
          <section><h3>Keywords</h3><div className="keywords">{analysis.data.keywords.map((word) => <span key={word}>{word}</span>)}</div></section>
          <section><h3>Possible action items</h3>{analysis.data.actions.length ? analysis.data.actions.map((item, index) =>
            <p key={index}><button className="cue-time" onClick={() => seek(item.start)}>{time(item.start)}</button> {item.text}</p>) : <p>No action cues found.</p>}</section>
        </div></>}
      </div>}
    </section>
  </>;
}

export function RecordingEditor({ id, languages, cap }: { id: string; languages: Record<string, string>; cap?: Capability }) {
  const query = useQueryClient();
  const router = useRouter();
  const entry = useQuery({ queryKey: ["entry", id], queryFn: () => api<Entry>("/recordings/" + id),
    refetchInterval: (q) => ["processing", "queued"].includes(q.state.data?.status ?? "") ? 1600 : false });
  const [error, setError] = useState("");
  const record = entry.data;
  if (entry.isPending) return <div className="card gated"><LoaderCircle className="spinner" /> Loading recording…</div>;
  if (!record) return <div className="card gated"><h1>Recording unavailable</h1><p>{entry.error?.message}</p>
    <Button asChild><Link href="/recordings">View library</Link></Button></div>;
  if (record.result && record.status === "completed") return <Transcript key={record.id} entry={record} languages={languages} cap={cap} />;
  return <><div className="page-heading"><div><Link href="/recordings" className="text-link small">Recordings</Link><h1>{record.title}</h1></div></div>
    <div className="card gated">
      {["queued", "processing"].includes(record.status) ? <LoaderCircle className="spinner" /> : <AudioLines />}
      <h2>{({ queued: "Queued for transcription", processing: "Transcribing recording", live: "Unfinished live session", failed: "Transcription failed" })[record.status] ?? record.status}</h2>
      <p>{record.error ?? (record.status === "live" ? "Return to the live studio to make a new recording." : "This page will update when processing completes.")}</p>
      {record.status === "failed" && record.keep_audio && <Button onClick={async () => {
        try { await api("/recordings/" + id + "/retry", { method: "POST" }); await entry.refetch(); }
        catch (err) { setError((err as Error).message); }
      }}><RotateCcw size={16} /> Retry transcription</Button>}
      {(record.status === "live" || record.status === "failed") && <Button variant="secondary" onClick={async () => {
        if (!window.confirm("Delete this recording?")) return;
        try {
          await api("/recordings/" + id, { method: "DELETE" });
          query.invalidateQueries({ queryKey: ["library"] }); query.invalidateQueries({ queryKey: ["analytics"] }); router.push("/recordings");
        } catch (err) { setError((err as Error).message); }
      }}><Trash2 size={16} /> Delete recording</Button>}
      {error && <p role="alert" className="inline-error">{error}</p>}
    </div></>;
}
