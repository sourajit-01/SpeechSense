"use client";

import Link from "next/link";
import dynamic from "next/dynamic";
import { usePathname, useRouter } from "next/navigation";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AudioLines, BarChart3, CircleHelp, CloudUpload, FileAudio2, FlaskConical,
  Headphones, LogOut, Menu, Mic, Moon, Settings2, Sun, X, type LucideIcon,
} from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";
import { api, ApiError, defaultLanguages, time, type Capability, type Entry, type Library, type User } from "@/lib/api";
import { Button } from "./ui/button";
import { UploadPanel } from "./upload";
import { LiveStudio } from "./live";
import { RecordingEditor } from "./recording";
import { TranscriptSearch } from "./search";
import { SignalSculpture } from "./signal-sculpture";

const AnalyticsView = dynamic(() => import("./reports").then((module) => module.AnalyticsView));
const EvidenceView = dynamic(() => import("./reports").then((module) => module.EvidenceView));
const mainLinks: [string, string][] = [["/", "Studio"], ["/recordings", "Recordings"], ["/search", "Search"]];
const reports: [string, string, LucideIcon][] = [
  ["/analytics", "Language analytics", BarChart3], ["/models", "Model comparison", AudioLines],
  ["/experiments", "Training runs", FlaskConical],
];

function BrandMark() {
  return <span className="brand-icon" aria-hidden="true"><i /><i /><i /><i /></span>;
}

function Brand() {
  return <Link href="/" className="brand"><BrandMark /> SpeechSense</Link>;
}

const inFlight = (status: string) => status === "queued" || status === "processing";
const Status = ({ value }: { value: string }) => <span className={"status-pill status-" + value}>
  <span />{value.replace(/^./, (letter) => letter.toUpperCase())}</span>;

function RecordingList({ items, languages, empty }: { items: Entry[]; languages: Record<string, string>; empty: string }) {
  if (!items.length) return <div className="library-empty">
    <span className="empty-icon"><Headphones size={22} /></span><strong>{empty}</strong>
  </div>;
  return <ul className="recording-list">{items.map((item) => <li key={item.id}>
    <Link href={"/recordings/" + item.id} className="recording-row">
      <span className="file-icon"><FileAudio2 size={19} /></span>
      <span className="recording-name"><strong>{item.title}</strong><small>
        {item.language ? (languages[item.language] ?? item.language) + " · " : ""}
        {new Date(item.created).toLocaleDateString()}
      </small></span>
      <span className="recording-duration">{time(item.duration)}</span><Status value={item.status} />
    </Link>
  </li>)}</ul>;
}

function Overview({ user, languages }: { user?: User | null; languages: Record<string, string> }) {
  const recent = useQuery({ queryKey: ["library", "", 0, 5], enabled: Boolean(user),
    queryFn: () => api<Library>("/recordings?size=5"),
    refetchInterval: (query) => query.state.data?.items.some((entry) => inFlight(entry.status)) ? 2000 : false });
  return <>
    <section className="studio-home">
      <div className="hero-copy">
        <h1>Sound,<br /><span>in words.</span></h1>
        <p>Record or upload audio. Edit, translate, and share the transcript.</p>
        <div className="hero-buttons">
          <Button asChild><Link href="/live"><Mic size={19} /> Start recording</Link></Button>
          <Button asChild variant="secondary"><Link href="/upload"><CloudUpload size={19} /> Upload audio</Link></Button>
        </div>
      </div>
      <SignalSculpture />
    </section>
    <section className="recent">
      <div className="recent-head"><h2>Recent recordings</h2>
        {user && <Link href="/recordings" className="text-link">View all</Link>}</div>
      {recent.error ? <p className="inline-error">{recent.error.message}</p> :
        recent.isFetching && !recent.data ? <p className="card card-padding">Loading recordings…</p> :
        !user ? <div className="card guest-row"><Headphones size={22} /><p>Sign in to save and revisit your recordings.</p>
          <Link href="/login" className="text-link">Sign in</Link></div> :
        <div className="card"><RecordingList items={recent.data?.items ?? []} languages={languages}
          empty="Your first recording will appear here." /></div>}
    </section>
  </>;
}

function returnTarget() {
  const target = new URLSearchParams(window.location.search).get("next");
  if (!target?.startsWith("/") || target.startsWith("//") || target.includes("\\")) return "/";
  const url = new URL(target, window.location.origin);
  if (url.origin !== window.location.origin) return "/";
  return url.pathname + url.search + url.hash;
}

function Auth({ signup }: { signup: boolean }) {
  const router = useRouter();
  const query = useQueryClient();
  const [failure, setFailure] = useState("");
  const [pending, setPending] = useState(false);
  const [next, setNext] = useState("/");
  useEffect(() => { setNext(returnTarget()); }, []);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = Object.fromEntries(new FormData(event.currentTarget));
    setPending(true);
    setFailure("");
    try {
      const user = await api<User>("/auth/" + (signup ? "register" : "login"), { method: "POST", body: JSON.stringify(data) });
      query.setQueryData(["user"], user);
      query.invalidateQueries({ queryKey: ["library"] });
      router.replace(returnTarget());
    } catch (error) { setFailure((error as Error).message); }
    finally { setPending(false); }
  }
  const otherRoute = (signup ? "/login" : "/register") + (next === "/" ? "" : "?next=" + encodeURIComponent(next));
  return <div className="auth-wrap"><section className="card auth-card">
    <BrandMark /><h1>{signup ? "Create your account" : "Sign in"}</h1>
    <p>{signup ? "Make a private workspace for your recordings." : "Open your recording workspace."}</p>
    <form onSubmit={submit} className="form-stack">
      <label>Email<input autoComplete="email" name="email" type="email" required maxLength={254} /></label>
      <label>Password<input autoComplete={signup ? "new-password" : "current-password"} name="password"
        type="password" required minLength={12} maxLength={128} /></label>
      {signup && <small>Use at least 12 characters.</small>}
      {failure && <p role="alert" className="inline-error">{failure}</p>}
      <Button disabled={pending}>{pending ? "Please wait…" : signup ? "Create account" : "Sign in"}</Button>
    </form>
    <p className="auth-footer">{signup ? "Already registered? " : "New to SpeechSense? "}
      <Link href={otherRoute}>{signup ? "Sign in" : "Create an account"}</Link></p>
  </section></div>;
}

function SignInGate({ path }: { path: string }) {
  const next = "?next=" + encodeURIComponent(path);
  return <div className="auth-wrap"><section className="card auth-card"><BrandMark />
    <h1>Sign in to continue</h1><p>Your recordings and transcripts are private to your account.</p>
    <div className="gate-actions"><Button asChild><Link href={"/login" + next}>Sign in</Link></Button>
      <Link className="text-link" href={"/register" + next}>Create an account</Link></div>
  </section></div>;
}

function LibraryView({ languages }: { languages: Record<string, string> }) {
  const [page, setPage] = useState(0);
  const size = 25;
  const library = useQuery({ queryKey: ["library", "", page, size], queryFn: () =>
    api<Library>(`/recordings?size=${size}&offset=${page * size}`),
    refetchInterval: (q) => q.state.data?.items.some((item) => inFlight(item.status)) ? 2000 : false });
  const pages = Math.ceil((library.data?.total ?? 0) / size);
  return <><div className="page-heading"><div><h1>Recordings</h1><p>Open a recording to work on its transcript.</p></div>
    <Button asChild><Link href="/upload"><CloudUpload size={18} /> Upload audio</Link></Button></div>
    <section className="card">
      {library.error && <p role="alert" className="card-padding inline-error">{library.error.message}</p>}
      {library.isPending ? <p className="card-padding">Loading recordings…</p> :
        <RecordingList items={library.data?.items ?? []} languages={languages} empty="No recordings yet." />}
      {(page > 0 || pages > 1) && <div className="pagination">
        <Button variant="secondary" size="small" disabled={!page} onClick={() => setPage((p) => p - 1)}>Previous</Button>
        <span>Page {page + 1} of {Math.max(pages, page + 1)}</span>
        <Button variant="secondary" size="small" disabled={page + 1 >= pages}
          onClick={() => setPage((p) => p + 1)}>Next</Button>
      </div>}
    </section></>;
}

function Settings({ user, cap }: { user: User; cap?: Capability }) {
  const query = useQueryClient();
  const router = useRouter();
  const [notice, setNotice] = useState("");
  const [pending, setPending] = useState(false);
  async function save(value: boolean) {
    setPending(true); setNotice("");
    try { query.setQueryData(["user"], await api<User>("/settings", {
      method: "PATCH", body: JSON.stringify({ keep_audio: value }),
    })); setNotice("Preference saved."); }
    catch (error) { setNotice((error as Error).message); }
    finally { setPending(false); }
  }
  async function logout() {
    try {
      await api("/auth/logout", { method: "POST" });
      query.clear(); query.setQueryData(["user"], null); router.replace("/");
    } catch (error) { setNotice((error as Error).message); }
  }
  return <><div className="page-heading"><div><h1>Settings</h1><p>{user.email}</p></div>
    <Button variant="secondary" onClick={logout}><LogOut size={16} /> Sign out</Button></div>
    <div className="work-grid">
      <section className="card card-padding"><h2>Privacy</h2>
        <label className="check-line"><input type="checkbox" checked={user.keep_audio} disabled={pending}
          onChange={(event) => { void save(event.target.checked); }} /> Keep the original audio by default</label>
        <p>Keep audio if you want to play it back while editing a transcript.</p>
        {cap && <p>Recordings expire after {cap.retention_days} days.</p>}
        {notice && <p role="status">{notice}</p>}
      </section>
      <section className="card card-padding"><h2>Reports</h2>
        <div className="settings-reports">{reports.map(([href, label, Icon]) =>
          <Link href={href} key={href}><Icon size={18} /> {label}</Link>)}</div>
      </section>
    </div></>;
}

function About() {
  return <><div className="page-heading"><div><h1>About SpeechSense</h1><p>Every Voice. Every Language.</p></div></div>
    <section className="studio-home about-hero"><div className="hero-copy">
      <h2>Make conversations<br /><span>easier to revisit.</span></h2>
      <p>Turn audio into an editable transcript with timestamps, translations, and subtitles.</p>
      <div className="hero-buttons"><Button asChild><Link href="/register">Create an account</Link></Button>
        <Button asChild variant="secondary"><Link href="/live">Open live studio</Link></Button></div>
    </div><SignalSculpture /></section></>;
}

export function Workspace() {
  const path = usePathname();
  const router = useRouter();
  const [theme, setTheme] = useState("dark");
  const [mobile, setMobile] = useState(false);
  const service = useQuery({ queryKey: ["capabilities"], queryFn: () => api<Capability>("/capabilities"),
    refetchInterval: (query) => query.state.status === "error" ? 15_000 : false });
  const account = useQuery({ queryKey: ["user"], queryFn: async () => {
    try { return await api<User>("/settings"); }
    catch (error) { if (error instanceof ApiError && error.status === 401) return null; throw error; }
  } });
  const user = account.data;
  const languages: Record<string, string> = service.data?.languages ?? defaultLanguages;
  useEffect(() => {
    const current = localStorage.getItem("speechsense-theme");
    if (current === "light" || current === "dark") setTheme(current);
    function keyboard(event: KeyboardEvent) {
      if (event.key === "Escape") setMobile(false);
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault(); router.push("/search");
        setTimeout(() => document.getElementById("library-search")?.focus(), 150);
      }
    }
    window.addEventListener("keydown", keyboard);
    return () => window.removeEventListener("keydown", keyboard);
  }, [router]);

  function switchTheme() {
    const nextTheme = theme === "dark" ? "light" : "dark";
    setTheme(nextTheme);
    document.documentElement.dataset.theme = nextTheme;
    localStorage.setItem("speechsense-theme", nextTheme);
  }
  const ThemeIcon = theme === "dark" ? Sun : Moon;
  let content;
  if (path === "/") content = <Overview user={user} languages={languages} />;
  else if (path === "/about") content = <About />;
  else if (path === "/login" || path === "/register") content = <Auth key={path} signup={path === "/register"} />;
  else if (!user) content = account.isPending ? <p className="card-padding" aria-live="polite">Opening workspace…</p> : <SignInGate path={path} />;
  else if (path === "/upload") content = <UploadPanel cap={service.data} languages={languages} user={user} />;
  else if (path === "/live") content = <LiveStudio languages={languages} user={user} />;
  else if (path === "/recordings") content = <LibraryView languages={languages} />;
  else if (path === "/search") content = <TranscriptSearch semantic={Boolean(service.data?.semantic_search)} />;
  else if (path.startsWith("/recordings/")) content = <RecordingEditor key={path} id={path.split("/")[2]} languages={languages} cap={service.data} />;
  else if (path === "/settings") content = <Settings user={user} cap={service.data} />;
  else if (path === "/analytics") content = <AnalyticsView languages={languages} />;
  else if (path === "/models" || path === "/experiments") content = <EvidenceView experiments={path === "/experiments"} />;
  else content = <div className="card gated"><h1>Page not found</h1><Button asChild><Link href="/">Back to studio</Link></Button></div>;

  return <div className="shell">
    <a className="skip-link" href="#main-content">Skip to content</a>
    <header className="topbar">
      <div className="topbar-inner">
        <Brand />
        <nav id="main-navigation" className={"main-navigation" + (mobile ? " navigation-open" : "")} aria-label="Main">
          {mainLinks.map(([url, label]) => {
            const selected = url === "/" ? ["/", "/live", "/upload"].includes(path) : path.startsWith(url);
            return <Link className={selected ? "selected" : undefined} aria-current={selected ? "page" : undefined}
              key={url} href={url} onClick={() => setMobile(false)}>{label}</Link>;
          })}
        </nav>
        <div className="top-actions">
          <Button variant="ghost" size="icon" onClick={switchTheme} aria-label={theme === "dark" ? "Use light theme" : "Use dark theme"}><ThemeIcon size={19} /></Button>
          {user ? <Link href="/settings" className="profile" aria-label="Account settings" title={user.email}>
            {user.email.slice(0, 2).toUpperCase()}
          </Link> : <Button asChild variant="secondary" size="small"><Link href="/login">Sign in</Link></Button>}
          <Button size="icon" variant="ghost" className="mobile-menu"
            aria-controls="main-navigation" aria-expanded={mobile} aria-label={mobile ? "Close navigation" : "Open navigation"}
            onClick={() => setMobile((open) => !open)}>{mobile ? <X size={20} /> : <Menu size={20} />}</Button>
        </div>
      </div>
    </header>
    {service.isError && <div className="connection" role="status">SpeechSense is offline. Reconnect the local backend to process audio.</div>}
    <main id="main-content" className="main-content">{content}</main>
    <footer className="site-footer">{service.data && <span><i /> Local workspace</span>}
      <nav aria-label="More"><Link href="/about"><CircleHelp size={16} /> About SpeechSense</Link>
        {user && <Link href="/settings"><Settings2 size={16} /> Settings</Link>}</nav>
    </footer>
  </div>;
}

