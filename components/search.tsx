"use client";

import { useState, type FormEvent } from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { AudioLines, Search as SearchIcon } from "lucide-react";
import { api, time, type Library, type SemanticResults } from "@/lib/api";
import { Button } from "./ui/button";

export function TranscriptSearch({ semantic }: { semantic: boolean }) {
  const [input, setInput] = useState("");
  const [filter, setFilter] = useState("");
  const [mode, setMode] = useState<"meaning" | "exact">("meaning");
  const byMeaning = semantic && mode === "meaning";
  const meaning = useQuery({ queryKey: ["meaning", filter], enabled: byMeaning && filter.length >= 2,
    queryFn: ({ signal }) => api<SemanticResults>("/search/semantic?q=" + encodeURIComponent(filter), { signal }) });
  const exact = useQuery({ queryKey: ["exact", filter], enabled: !byMeaning && filter.length >= 2,
    queryFn: ({ signal }) => api<Library>("/recordings?size=25&q=" + encodeURIComponent(filter), { signal }) });
  const result = byMeaning ? meaning : exact;

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setFilter(input.trim());
  }

  return <>
    <div className="page-heading"><div><h1>Search transcripts</h1>
      <p>Find a passage and jump straight to it.</p></div></div>
    <section className="card search-card">
      <form className="search-form" onSubmit={submit}>
        <label className="search-field"><SearchIcon size={20} /><input id="library-search" type="search"
          aria-label="Search transcripts" value={input} onChange={(event) => setInput(event.target.value)}
          placeholder={byMeaning ? "Try “When is the deadline?”" : "Enter exact words or a recording name"}
          minLength={2} maxLength={200} required /></label>
        <Button type="submit">Search</Button>
      </form>
      {semantic && <div className="search-modes" role="group" aria-label="Search method">
        <button type="button" aria-pressed={byMeaning} onClick={() => setMode("meaning")}>By meaning</button>
        <button type="button" aria-pressed={!byMeaning} onClick={() => setMode("exact")}>Exact words</button>
      </div>}
      {filter.length >= 2 && <div className="search-results" aria-live="polite">
        {result.isFetching && <p>Searching your transcripts…</p>}
        {result.error && <p role="alert" className="inline-error">{result.error.message}</p>}
        {result.data && !result.data.items.length && <p>No matching passages yet.</p>}
        {byMeaning && Boolean(meaning.data?.items.length) && <ol className="search-matches">
          {meaning.data!.items.map((item) => <li key={item.recording_id + "-" + item.segment_id}>
            <Link href={`/recordings/${item.recording_id}#cue-${item.segment_id}`} className="search-match">
              <span className="search-match-time"><AudioLines size={17} /> {time(item.start)}</span>
              <span><strong>{item.title}</strong><span>{item.text}</span></span>
            </Link>
          </li>)}
        </ol>}
        {!byMeaning && Boolean(exact.data?.items.length) && <ol className="search-matches">
          {exact.data!.items.map((item) => <li key={item.id}><Link href={"/recordings/" + item.id} className="search-match">
            <span className="search-match-time"><AudioLines size={17} /></span><strong>{item.title}</strong>
          </Link></li>)}
        </ol>}
      </div>}
    </section>
  </>;
}

