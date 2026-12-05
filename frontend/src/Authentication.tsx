import { useEffect, useRef, useState } from "react";
import { ArrowUpRight, GitFork, LibraryBig, ShieldCheck } from "lucide-react";
import App from "./App";
import { api, ApiError } from "./api";
import { BrandMark, Loading, ThemeButton } from "./Design";
import type { Profile } from "./types";

type GoogleApi = {
  initialize: (options: { client_id: string; nonce: string; callback: (response: { credential: string }) => void }) => void;
  renderButton: (element: HTMLElement, options: { theme: string; size: string; text: string }) => void;
  disableAutoSelect: () => void;
};

function googleAccounts() {
  return (window as Window & { google?: { accounts: { id: GoogleApi } } }).google?.accounts.id;
}

let loadingScript: Promise<void> | undefined;
function loadGoogle() {
  if (googleAccounts()) return Promise.resolve();
  loadingScript ??= new Promise<void>((resolve, reject) => {
    const script = document.createElement("script");
    script.src = "https://accounts.google.com/gsi/client";
    script.async = true;
    script.onload = () => resolve();
    script.onerror = () => {
      loadingScript = undefined;
      script.remove();
      reject(new Error("Could not load Google Sign-In."));
    };
    document.head.appendChild(script);
  });
  return loadingScript;
}

function GoogleButton({ clientId, onLogin }: { clientId: string; onLogin: (profile: Profile) => void }) {
  const container = useRef<HTMLDivElement>(null);
  const pendingChallenge = useRef<ReturnType<typeof api.challenge> | undefined>(undefined);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let current = true;
    pendingChallenge.current ??= api.challenge();
    Promise.all([pendingChallenge.current, loadGoogle()]).then(([{ nonce }]) => {
      const google = googleAccounts();
      if (!current || !container.current) return;
      if (!google) throw new Error("Google Sign-In is currently unavailable.");
      container.current.replaceChildren();
      google.initialize({
        client_id: clientId,
        nonce,
        callback: ({ credential }) => {
          if (!current) return;
          api.googleLogin(credential).then((profile) => { if (current) onLogin(profile); })
            .catch((err: Error) => { if (current) setError(err.message); });
        },
      });
      google.renderButton(container.current, { theme: "outline", size: "large", text: "signin_with" });
    }).catch((err: Error) => { if (current) setError(err.message); });
    return () => { current = false; };
  }, [attempt, clientId, onLogin]);
  return <>
    <div ref={container} />
    {error && <><p role="alert" className="error">{error}</p><button type="button" className="secondary" onClick={() => {
      pendingChallenge.current = undefined;
      setError("");
      setAttempt((value) => value + 1);
    }}>Refresh sign-in</button></>}
  </>;
}

export default function Authentication() {
  const [profile, setProfile] = useState<Profile | null>(null);
  const [config, setConfig] = useState<Awaited<ReturnType<typeof api.authConfig>> | null>(null);
  const [pending, setPending] = useState(true);
  const [error, setError] = useState("");
  const [restore, setRestore] = useState(0);
  useEffect(() => {
    let current = true;
    Promise.all([api.authConfig(), api.profile().catch((err: Error) => {
      if (err instanceof ApiError && err.status === 401) return null;
      throw err;
    })]).then(([nextConfig, user]) => {
      if (current) {
        setConfig(nextConfig);
        setProfile(user?.mode === "demo" ? null : user);
      }
    }).catch((err: Error) => { if (current) setError(err.message); })
      .finally(() => { if (current) setPending(false); });
    const expire = () => { setProfile(null); setError("Your session expired. Sign in again."); };
    window.addEventListener("echo-session-expired", expire);
    return () => { current = false; window.removeEventListener("echo-session-expired", expire); };
  }, [restore]);

  async function logout() {
    if (profile && profile.mode !== "demo") await api.logout();
    googleAccounts()?.disableAutoSelect();
    setError("");
    setProfile(null);
  }
  if (profile) return <App key={profile.id} profile={profile} onLogout={logout} />;
  return <main className="signin-shell">
    <div className="signin-frame">
    <div className="signin-top"><div className="brand"><BrandMark /><span><strong>ECHO</strong><small>Adaptive organizational intelligence</small></span></div><ThemeButton /></div>
    <section className="signin-card" aria-labelledby="signin-title">
      <div className="signin-form"><p className="eyebrow">{config?.demo_enabled || config?.department_demo ? "NEXUS TECHNOLOGIES · SYNTHETIC DEMO" : "ORGANIZATION WORKSPACE"}</p>
      <h1 id="signin-title">Sign in to ECHO</h1>
      <p>Access your department’s decisions and shared organizational memory.</p>
      {pending && <Loading label="Checking your session…" />}
      {error && <p className="error" role="alert">{error}</p>}
      {!pending && config?.google_client_id && <GoogleButton clientId={config.google_client_id} onLogin={setProfile} />}
      {!pending && config?.demo_enabled && <>
        <button className="primary" onClick={() => api.profile().then(setProfile).catch((err: Error) => setError(err.message))}>
          Enter local development demo
        </button>
        <p className="signin-note">Development demo uses an isolated identity without Google authentication.</p>
      </>}
      {!pending && config?.department_demo && <div className="demo-identities">
        <p>Choose a local development identity. These accounts use synthetic data.</p>
        {Object.entries({ engineering: "Engineering", finance: "Finance", security: "Security & Compliance", product: "Product & Operations" })
          .filter(([department]) => config.department_demo?.includes(department)).map(([department, label]) =>
            <button className="secondary" key={department} onClick={() => api.demoLogin(department).then(setProfile)
              .catch((err: Error) => setError(err.message))}>{label}<ArrowUpRight size={14} aria-hidden="true" /></button>)}
      </div>}
      {!pending && !config?.google_client_id && !config?.demo_enabled && !config?.department_demo && <p className="signin-note">Ask your ECHO administrator to configure Google Sign-In.</p>}
      {!pending && !config && <button className="secondary" onClick={() => {
        setError(""); setPending(true); setRestore((value) => value + 1);
      }}>Retry connection</button>}
      </div>
      <aside className="signin-context">
        <div><p className="eyebrow">AFTER SIGN-IN</p><h2>From proposals to evidence</h2></div>
        <ul>
          <li><ShieldCheck size={17} aria-hidden="true" /><span>Check a proposal against established premises in Guard.</span></li>
          <li><LibraryBig size={17} aria-hidden="true" /><span>Browse source records your organization has shared with you.</span></li>
          <li><GitFork size={17} aria-hidden="true" /><span>Inspect intelligence findings and the decisions they affect.</span></li>
        </ul>
      </aside>
    </section>
    </div>
  </main>;
}
