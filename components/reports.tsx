"use client";

import { useQuery } from "@tanstack/react-query";
import { Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { FlaskConical, Scale } from "lucide-react";
import { api, pct, time, type Analytics, type Evidence } from "@/lib/api";

export function AnalyticsView({ languages }: { languages: Record<string, string> }) {
  const data = useQuery({ queryKey: ["analytics"], queryFn: () => api<Analytics>("/analytics") });
  const rows = Object.entries(data.data?.languages ?? {}).map(([code, count]) => ({ language: languages[code] ?? (code === "und" ? "Undetermined" : code), count }));
  return <><div className="page-heading"><div><h1>Language analytics</h1>
    <p>Detected languages and processing totals from your recordings.</p></div></div>
    {data.error && <p className="inline-error" role="alert">{data.error.message}</p>}
    <div className="stats-grid">{[["Recordings", data.data?.total], ["Completed", data.data?.states.completed ?? 0],
      ["Transcribed audio", time(data.data?.duration ?? null)]].map(([name, value]) => <div className="stat" key={name}><div><p>{name}</p><strong>{value ?? "—"}</strong></div></div>)}</div>
    <section className="card card-padding"><h2>Completed recordings by language</h2>
      {rows.length ? <><div aria-hidden="true" className="chart"><ResponsiveContainer width="100%" height={260}>
        <BarChart data={rows}><CartesianGrid vertical={false} stroke="var(--border)" /><XAxis dataKey="language" stroke="var(--muted)" />
          <YAxis allowDecimals={false} stroke="var(--muted)" /><Tooltip contentStyle={{ background: "var(--panel)", borderColor: "var(--border)" }} />
          <Bar dataKey="count" name="Recordings" fill="#8172ff" radius={[5, 5, 0, 0]} /></BarChart></ResponsiveContainer></div>
        <ul className="language-counts">{rows.map((row) => <li key={row.language}>{row.language}<strong>{row.count}</strong></li>)}</ul></> :
        <div className="library-empty">{data.isPending ? "Loading language counts…" : "Language counts will appear after your first transcript."}</div>}
    </section></>;
}

export function EvidenceView({ experiments }: { experiments: boolean }) {
  const data = useQuery({ queryKey: ["evidence"], queryFn: () => api<Evidence>("/evidence") });
  const result = data.data;
  const training = result?.training;
  const reports = [result?.baseline, result?.["quality-base"], result?.["hf-baseline"], result?.adapted,
    result?.["quantized-adapter"], result?.wav2vec].filter((report) => report !== undefined);
  const expanded = [result?.["expanded-baseline"], result?.["expanded-quality"]].filter((report) => report !== undefined);
  const languages = [...new Set(reports.flatMap((report) => Object.keys(report.metrics).filter((key) => key.startsWith("language/"))))];
  const mixed = Object.entries(result?.codeswitch?.metrics ?? {}).filter(([key]) => key.startsWith("code_switch/"));
  const translations = Object.entries(result?.translation?.directions ?? {});
  return <><div className="page-heading"><div><h1>{experiments ? "Training runs" : "Model comparison"}</h1>
    <p>{experiments ? "Recorded fine-tuning parameters and epoch metrics." : "Measured ASR metrics from held-out evaluation recordings."}</p></div></div>
    {data.error && <p className="inline-error" role="alert">{data.error.message}</p>}
    {experiments && training ? <section className="card card-padding">
      <h2>{training.name}</h2><p>{training.device.toUpperCase()} · {training.trainable_parameters.toLocaleString()} trainable parameters · {training.elapsed_seconds.toFixed(0)} s</p>
      <div className="chart" aria-hidden="true"><ResponsiveContainer width="100%" height={240}><LineChart data={training.history}>
        <CartesianGrid vertical={false} stroke="var(--border)" /><XAxis dataKey="epoch" stroke="var(--muted)" /><YAxis stroke="var(--muted)" />
        <Tooltip contentStyle={{ background: "var(--panel)", borderColor: "var(--border)" }} />
        <Line dataKey="train_loss" name="Training loss" stroke="#8574ff" /><Line dataKey="validation_loss" name="Validation loss" stroke="#11b8d1" />
      </LineChart></ResponsiveContainer></div>
      <div className="table-scroll"><table><thead><tr><th>Epoch</th><th>Train loss</th><th>Validation loss</th></tr></thead>
        <tbody>{training.history.map((row) => <tr key={row.epoch}><td>{row.epoch}</td><td>{row.train_loss.toFixed(4)}</td><td>{row.validation_loss.toFixed(4)}</td></tr>)}</tbody></table></div>
    </section> : !experiments && reports.length ? <><section className="card card-padding">
      <h2>Held-out benchmark</h2><p>WER and CER vary by language. Each row shows its sample count. Lower error rates are better.</p>
      <div className="table-scroll"><table><thead><tr><th>Model</th><th>Language</th><th>Clips</th><th>WER</th><th>CER</th><th>Lang. ID</th><th>P95</th><th>RTF</th></tr></thead>
        <tbody>{reports.flatMap((report) => languages.flatMap((lang) => {
          const metric = report.metrics[lang];
          return metric ? [<tr key={report.model + lang}><td>{report.model}</td><td>{lang.slice(9).toUpperCase()}</td>
            <td>{metric.utterances}</td><td>{pct(metric.wer)}</td><td>{pct(metric.cer)}</td><td>{pct(metric.lid_accuracy)}</td>
            <td>{metric.p95_seconds.toFixed(2)} s</td><td>{metric.rtf.toFixed(2)}×</td></tr>] : [];
        }))}</tbody></table></div>
    </section>{expanded.length > 0 && <section className="card card-padding report-card">
      <h2>Expanded batch comparison</h2>
      <p>Word error rate and processing time on the same held-out audio.</p>
      <div className="table-scroll"><table><thead><tr><th>Model</th><th>Audio</th><th>Clips</th><th>WER</th><th>CER</th><th>P95</th><th>RTF</th></tr></thead>
        <tbody>{expanded.flatMap((report) => Object.entries(report.metrics).filter(([key]) =>
          key.startsWith("cohort/")).map(([key, row]) => <tr key={report.model + key}>
          <td>{report.model}</td><td>{key.slice(7)}</td><td>{row.utterances}</td><td>{pct(row.wer)}</td>
          <td>{pct(row.cer)}</td><td>{row.p95_seconds.toFixed(2)} s</td><td>{row.rtf.toFixed(2)}×</td>
        </tr>))}</tbody></table></div>
    </section>}{mixed.length > 0 && <section className="card card-padding report-card"><h2>Code-switched speech</h2>
      <div className="table-scroll"><table><thead><tr><th>Language pair</th><th>Clips</th><th>WER</th><th>CER</th></tr></thead><tbody>
        {mixed.map(([key, scores]) => <tr key={key}><td>{key.slice(12)}</td><td>{scores.utterances}</td>
          <td>{pct(scores.wer)}</td><td>{pct(scores.cer)}</td></tr>)}</tbody></table></div></section>}
      {translations.length > 0 && <section className="card card-padding report-card"><h2>Translation from ASR transcripts</h2>
        <div className="table-scroll"><table><thead><tr><th>Direction</th><th>Pairs</th><th>BLEU</th><th>chrF</th></tr></thead><tbody>
          {translations.map(([key, scores]) => <tr key={key}><td>{key.toUpperCase()}</td><td>{scores.examples.length}</td>
            <td>{scores.bleu.toFixed(1)}</td><td>{scores.chrf.toFixed(1)}</td></tr>)}</tbody></table></div></section>}</> : <div className="card gated">{experiments ? <FlaskConical /> : <Scale />}<h2>{data.isPending ? "Loading evidence…" : "No published measurements"}</h2>
      <p>Reports appear here when reproducible evaluation artifacts are available.</p></div>}
  </>;
}
