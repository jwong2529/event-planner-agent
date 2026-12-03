import { useState } from "react";
import { cancelEvent, rescheduleEvent } from "../api/client.js";

const eventTimeFormat = new Intl.DateTimeFormat(undefined, {
  dateStyle: "medium",
  timeStyle: "short",
});

function localInputValue(iso) {
  const date = new Date(iso);
  const local = new Date(date.getTime() - date.getTimezoneOffset() * 60_000);
  return local.toISOString().slice(0, 16);
}

function editedTime(value, original) {
  // Preserve the original offset and instant when the field was left unchanged.
  if (value === localInputValue(original)) return new Date(original);
  const date = new Date(value);
  if (!Number.isFinite(date.getTime()) || localInputValue(date) !== value) {
    throw new Error("Choose a valid time in your time zone.");
  }
  return date;
}

function ScheduledEventCard({ event, onUpdate }) {
  const [action, setAction] = useState(null);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const cancelled = event.status === "cancelled";

  function selectAction(nextAction) {
    setError("");
    setAction(nextAction);
  }

  async function submit(eventSubmit) {
    eventSubmit.preventDefault();
    if (pending) return;
    const fields = new FormData(eventSubmit.currentTarget);
    setError("");
    setPending(true);
    try {
      let updated;
      if (action === "reschedule") {
        const start = editedTime(fields.get("start"), event.start_iso);
        const end = editedTime(fields.get("end"), event.end_iso);
        if (end <= start) throw new Error("End time must be after start time.");
        updated = await rescheduleEvent({
          event_id: event.event_id,
          new_start_iso: start.toISOString(),
          new_end_iso: end.toISOString(),
        });
      } else {
        updated = await cancelEvent({ event_id: event.event_id });
      }
      onUpdate(updated);
      setAction(null);
    } catch (err) {
      setError(err.message);
    } finally {
      setPending(false);
    }
  }

  return (
    <article className="proposal-card">
      <h3>{event.title}</h3>
      <p>{event.venue_name}</p>
      <p>{eventTimeFormat.formatRange(new Date(event.start_iso), new Date(event.end_iso))}</p>
      <p className={`event-status ${event.status}`} role="status">
        {event.status === "rescheduled" ? "Rescheduled" : cancelled ? "Cancelled" : "Confirmed"}
      </p>

      {!cancelled && action === null && (
        <div>
          <button type="button" onClick={() => selectAction("reschedule")}>Reschedule</button>
          {" "}
          <button type="button" onClick={() => selectAction("cancel")}>Cancel event</button>
        </div>
      )}

      {action && (
        <form onSubmit={submit}>
          <fieldset disabled={pending}>
            {action === "reschedule" ? (
              <>
                <legend>New times ({Intl.DateTimeFormat().resolvedOptions().timeZone})</legend>
                <label>Start <input name="start" type="datetime-local" defaultValue={localInputValue(event.start_iso)} required /></label>
                {" "}
                <label>End <input name="end" type="datetime-local" defaultValue={localInputValue(event.end_iso)} required /></label>
              </>
            ) : (
              <legend>Cancel this event?</legend>
            )}
            {" "}
            <button type="submit">
              {action === "reschedule" ? "Save new times" : "Yes, cancel event"}
            </button>
            {" "}
            <button type="button" onClick={() => selectAction(null)}>Back</button>
          </fieldset>
        </form>
      )}
      {error && <p role="alert">{error}</p>}
    </article>
  );
}

export default function ScheduledEventsPanel({ events, onUpdate }) {
  return (
    <section className="panel scheduled-events" aria-labelledby="scheduled-events-heading">
      <h2 id="scheduled-events-heading">Scheduled events</h2>
      {events.length === 0 && <p className="empty-state">Confirmed plans will appear here.</p>}
      <div className="proposals-grid">
        {events.map((event) => (
          <ScheduledEventCard key={event.event_id} event={event} onUpdate={onUpdate} />
        ))}
      </div>
    </section>
  );
}
