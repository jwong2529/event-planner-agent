import { useState } from "react";
import { fetchAvailability } from "../api/client.js";

export default function AvailabilityPanel({ participants }) {
  const [timezone, setTimezone] = useState(() => Intl.DateTimeFormat().resolvedOptions().timeZone);
  const [result, setResult] = useState(null);
  const [pending, setPending] = useState(false);
  const selection = JSON.stringify([participants, timezone]);

  async function checkAvailability(event) {
    event.preventDefault();
    setPending(true);
    setResult(null);
    try {
      const data = await fetchAvailability(participants, timezone.trim());
      setResult({ selection, data });
    } catch (error) {
      setResult({ selection, error: error.message });
    } finally {
      setPending(false);
    }
  }

  const current = result?.selection === selection ? result : null;
  return (
    <details className="panel availability-panel">
      <summary>Shared availability</summary>
      <form onSubmit={checkAvailability}>
        <div>
          <label htmlFor="event-timezone">Event time zone</label>
          <input id="event-timezone" value={timezone} onChange={(e) => setTimezone(e.target.value)} required />
        </div>
        <button type="submit" disabled={participants.length < 2 || pending}>
          {pending ? "Checking…" : "Check availability"}
        </button>
      </form>
      {current?.error && <p role="alert">{current.error}</p>}
      {current?.data && <AvailableWindows data={current.data} timezone={timezone.trim()} />}
    </details>
  );
}

function AvailableWindows({ data, timezone }) {
  const format = new Intl.DateTimeFormat(undefined, {
    dateStyle: "medium", timeStyle: "short", timeZone: timezone,
  });
  return (
    <div role="status">
      {data.source === "local" && <p>Based on events saved in this app.</p>}
      {data.windows.length === 0 ? <p>No shared windows found.</p> : (
        <ul>
          {data.windows.map((window) => (
            <li key={window.start_iso}>
              {format.formatRange(new Date(window.start_iso), new Date(window.end_iso))}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
