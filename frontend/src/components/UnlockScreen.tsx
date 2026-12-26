import { useEffect, useRef, useState, type FormEvent } from "react";
import { KeyRound } from "lucide-react";
import { ApiAuthError, unlockDashboard } from "../api/client";

export function UnlockScreen({ onUnlock }: { onUnlock: () => void }) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    document.title = "Unlock · CineSniper";
    inputRef.current?.focus();
  }, []);

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const input = inputRef.current;
    const token = input?.value.trim();
    if (!input || !token || busy) return;

    input.value = "";
    setBusy(true);
    setError("");
    try {
      await unlockDashboard(token);
      onUnlock();
    } catch (err) {
      setError(err instanceof ApiAuthError ? "The API token was rejected. Try again." : "Could not verify the API token. Check the backend connection and try again.");
      input.focus();
    } finally {
      setBusy(false);
    }
  };

  return (
    <main className="cs-unlock">
      <form className="cs-card cs-unlock-card" onSubmit={submit} aria-labelledby="cs-unlock-title">
        <span className="cs-brand-mark" aria-hidden="true"><KeyRound size={18} /></span>
        <h1 className="cs-page-title" id="cs-unlock-title">Unlock <em>CineSniper</em></h1>
        <div className="cs-field">
          <label htmlFor="cs-api-token">API token</label>
          <input
            ref={inputRef}
            id="cs-api-token"
            className="cs-input"
            type="password"
            autoComplete="off"
            required
            readOnly={busy}
            aria-describedby={error ? "cs-unlock-error" : undefined}
            onChange={() => setError("")}
          />
        </div>
        {error && <p className="cs-banner cs-banner-danger" role="alert" id="cs-unlock-error">{error}</p>}
        <button className="cs-btn cs-btn-primary" type="submit" disabled={busy}>{busy ? "Checking…" : "Unlock"}</button>
      </form>
    </main>
  );
}
