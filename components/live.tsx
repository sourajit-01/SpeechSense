"use client";

import { Activity, CircleStop, Mic2, Radio, RotateCcw } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api, time, type Entry, type Segment, type User } from "@/lib/api";
import { Button } from "./ui/button";
import { LanguageSelect } from "./upload";

type SocketMessage = { type: string; next?: number; id?: string; segments?: Segment[]; language?: string;
  latency?: number; rtf?: number; message?: string; end_frame?: number; delivery?: number };
type Capture = Awaited<ReturnType<typeof microphone>>;

async function microphone(onAudio: (data: ArrayBuffer) => void) {
  const media = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true }, video: false });
  const context = new AudioContext();
  try {
    await context.audioWorklet.addModule("/live-processor.js");
    const input = context.createMediaStreamSource(media);
    const processor = new AudioWorkletNode(context, "speechsense-input", { numberOfInputs: 1, numberOfOutputs: 1, outputChannelCount: [1] });
    const silence = context.createGain();
    silence.gain.value = 0;
    processor.port.onmessage = (event: MessageEvent<ArrayBuffer>) => onAudio(event.data);
    input.connect(processor).connect(silence).connect(context.destination);
    await context.resume();
    return { stop() {
      processor.port.onmessage = null;
      media.getTracks().forEach((track) => track.stop());
      void context.close();
    } };
  } catch (error) {
    media.getTracks().forEach((track) => track.stop());
    void context.close();
    throw error;
  }
}

class LiveSession {
  private socket?: WebSocket;
  private timer?: ReturnType<typeof setTimeout>;
  private capture?: Capture;
  private pending = new Map<number, ArrayBuffer>();
  private capturedAt = new Map<number, number>();
  private next = 0;
  private sent = 0;
  private acked = 0;
  private retries = 0;
  private ready = false;
  private stopped = false;
  private stopSent = false;
  private disposed = false;
  get isSaving() { return this.stopped; }

  constructor(private onMessage: (event: SocketMessage) => void) {}
  async begin(title: string, language: string, retain: boolean) {
    if (!navigator.mediaDevices?.getUserMedia || typeof AudioWorkletNode === "undefined")
      throw new Error("Microphone capture requires browser permission and HTTPS or localhost.");
    this.capture = await microphone((data) => this.enqueue(data));
    if (this.disposed) { this.capture.stop(); return; }
    const record = await api<Entry>("/recordings/live", {
      method: "POST", body: JSON.stringify({ title, language, retain }),
    });
    if (this.disposed) return;
    this.connect(record.id);
  }
  private connect(id: string) {
    if (this.disposed) return;
    const ws = location.protocol === "https:" ? "wss:" : "ws:";
    const endpoint = process.env.NEXT_PUBLIC_SPEECH_WS ?? (location.port === "3000"
      ? ws + "//" + location.hostname + ":8000" : ws + "//" + location.host);
    const socket = this.socket = new WebSocket(endpoint + "/api/live/" + id);
    this.ready = false;
    this.stopSent = false;
    socket.onmessage = (message) => {
      const event = JSON.parse(message.data) as SocketMessage;
      if (event.type === "ready" || event.type === "ack") {
        if (event.type === "ready") {
          this.ready = true; this.retries = 0; this.sent = event.next ?? 0;
        }
        this.acked = event.next ?? 0;
        for (const sequence of this.pending.keys()) if (sequence < this.acked) this.pending.delete(sequence);
        this.flush();
      }
      if (event.end_frame) {
        const captured = this.capturedAt.get(event.end_frame - 1);
        if (captured !== undefined) event.delivery = (performance.now() - captured) / 1000;
      }
      if (event.type === "saved") this.dispose();
      this.onMessage(event);
    };
    socket.onclose = (event) => {
      if (this.disposed) return;
      this.ready = false;
      if (event.code === 4400 || event.code === 4403 || ++this.retries > 7) {
        this.onMessage({ type: "fatal", message: "The connection could not be recovered." });
        this.dispose();
        return;
      }
      this.onMessage({ type: "reconnecting" });
      this.timer = setTimeout(() => this.connect(id), Math.min(4500, 350 * 2 ** this.retries));
    };
  }
  private enqueue(data: ArrayBuffer) {
    if (this.disposed || this.stopped) return;
    let amplitude = 0;
    const view = new DataView(data);
    for (let i = 0; i < data.byteLength; i += 16) amplitude = Math.max(amplitude, Math.abs(view.getInt16(i, true)) / 32768);
    this.onMessage({ type: "level", next: this.next + 1, latency: amplitude });
    if (this.pending.size >= 350) {
      this.onMessage({ type: "fatal", message: "The 35-second connection buffer filled. Start a new recording." });
      this.dispose();
      return;
    }
    const packet = new ArrayBuffer(data.byteLength + 4);
    this.capturedAt.set(this.next, performance.now());
    this.capturedAt.delete(this.next - 360);
    new DataView(packet).setUint32(0, this.next, true);
    new Uint8Array(packet, 4).set(new Uint8Array(data));
    this.pending.set(this.next++, packet);
    this.flush();
  }
  private flush() {
    const socket = this.socket;
    if (!this.ready || socket?.readyState !== WebSocket.OPEN) return;
    while (this.sent < this.next && socket.bufferedAmount < 512_000) {
      const value = this.pending.get(this.sent++);
      if (value) socket.send(value);
    }
    if (this.stopped && this.acked === this.next && !this.stopSent) {
      socket.send("stop");
      this.stopSent = true;
    }
  }
  stop() { this.stopped = true; this.capture?.stop(); this.capture = undefined; this.flush(); }
  dispose() {
    this.disposed = true;
    this.capture?.stop(); this.capture = undefined;
    if (this.timer) clearTimeout(this.timer);
    this.socket?.close();
  }
}

export function LiveStudio({ languages, user }: { languages: Record<string, string>; user: User }) {
  const query = useQueryClient();
  const session = useRef<LiveSession | null>(null);
  const [title, setTitle] = useState("");
  const [language, setLanguage] = useState("auto");
  const [retain, setRetain] = useState(user.keep_audio);
  const [state, setState] = useState("idle");
  const [error, setError] = useState("");
  const [elapsed, setElapsed] = useState(0);
  const [levels, setLevels] = useState<number[]>(Array(55).fill(.025));
  const [finals, setFinals] = useState<Segment[]>([]);
  const [partial, setPartial] = useState<Segment[]>([]);
  const [detected, setDetected] = useState("");
  const [latency, setLatency] = useState<number>();
  const [rtf, setRtf] = useState<number>();
  const [delivery, setDelivery] = useState<number>();
  const [saved, setSaved] = useState("");
  const [stopping, setStopping] = useState(false);
  useEffect(() => () => session.current?.dispose(), []);
  const recording = ["recording", "reconnecting", "starting", "saving"].includes(state);

  async function start() {
    setError(""); setElapsed(0); setState("starting"); setSaved(""); setFinals([]); setPartial([]);
    setDetected(""); setLevels(Array(55).fill(.025)); setLatency(undefined); setRtf(undefined); setDelivery(undefined); setStopping(false);
    session.current?.dispose();
    const run = new LiveSession((event) => {
      if (event.type === "ready") { setState(run.isSaving ? "saving" : "recording"); setFinals(event.segments ?? []); setPartial([]); }
      if (event.type === "level") {
        setElapsed((event.next ?? 0) / 10);
        setLevels((values) => [...values.slice(1), Math.max(.025, event.latency ?? 0)]);
      }
      if (event.type === "partial" || event.type === "final") {
        if (event.type === "final") { setFinals(event.segments ?? []); setPartial([]); }
        else setPartial(event.segments ?? []);
        if (event.language) setDetected(event.language);
        if (typeof event.latency === "number") setLatency(event.latency);
        if (typeof event.rtf === "number") setRtf(event.rtf);
        if (typeof event.delivery === "number") setDelivery(event.delivery);
      }
      if (event.type === "reconnecting") setState("reconnecting");
      if (event.type === "error" || event.type === "fatal") setError(event.message ?? "Live studio error.");
      if (event.type === "fatal") { setState("idle"); setStopping(false); }
      if (event.type === "saved") {
        setStopping(false); setState("saved"); setSaved(event.id ?? "");
        query.invalidateQueries({ queryKey: ["library"] }); query.invalidateQueries({ queryKey: ["analytics"] });
      }
    });
    session.current = run;
    try { await run.begin(title.trim() || "Microphone recording", language, retain); }
    catch (failure) { run.dispose(); setState("idle"); setError((failure as Error).message); }
  }

  return <><div className="page-heading"><div><h1>Live studio</h1>
    <p>Record from your microphone with chunk-based, near-real-time transcription.</p></div></div>
    <div className="work-grid">
      <section className="card card-padding studio">
        <div className="section-header"><h2><Radio size={19} /> Microphone</h2><span className={"status-pill " + (recording ? "status-live" : "")}><span />{state}</span></div>
        <div className="microphone-meter" aria-hidden="true"><div className="meter-axis" />{levels.map((level, index) =>
          <i key={index} style={{ height: Math.min(95, 5 + level * 150) + "%" }} />)}</div>
        <div className="studio-clock" aria-label="Recording length">{time(elapsed)}</div>
        <div className="studio-buttons">{recording ?
          <Button variant="danger" disabled={elapsed < .1 || stopping} onClick={() => {
            setState("saving"); setStopping(true); session.current?.stop();
          }}><CircleStop size={17} /> Stop and save</Button> :
          <Button onClick={start}>{state === "saved" ? <RotateCcw size={16} /> : <Mic2 size={17} />}{state === "saved" ? "Record again" : "Start recording"}</Button>}
          {saved && <Button asChild variant="secondary"><Link href={"/recordings/" + saved}>Open saved recording</Link></Button>}</div>
        {error && <p className="inline-error" role="alert">{error}</p>}
      </section>
      <aside className="card card-padding upload-options">
        <h2><Activity size={18} /> Session settings</h2>
        <fieldset disabled={recording}><label>Recording name<input value={title} maxLength={180} onChange={(event) => setTitle(event.target.value)} placeholder="Microphone recording" /></label>
          <label>Spoken language<LanguageSelect languages={languages} value={language} onChange={setLanguage} /></label>
          <label className="check-line"><input type="checkbox" checked={retain} onChange={(event) => setRetain(event.target.checked)} /> Keep original audio</label></fieldset>
        <p className="small">Language: {detected ? languages[detected] ?? detected : "—"}</p>
        <p className="small">Latest inference: {latency === undefined ? "—" : latency.toFixed(2) + " s"}</p>
        <p className="small">Frame to transcript: {delivery === undefined ? "—" : delivery.toFixed(2) + " s"}</p>
        <p className="small">Inference real-time factor: {rtf === undefined ? "—" : rtf.toFixed(2) + "×"}</p>
      </aside>
    </div>
    <section className="card card-padding live-text"><h2>Live transcript</h2>
      {!finals.length && !partial.length && <div className="library-empty"><Mic2 size={20} /><p>Recognized speech will appear here.</p></div>}
      {finals.map((cue) => <p key={cue.id}><time>{time(cue.start)}</time>{cue.text}</p>)}
      {partial.map((cue) => <p className="partial" key={cue.id}><time>{time(cue.start)}</time>{cue.text} <small>Partial</small></p>)}
    </section>
  </>;
}

