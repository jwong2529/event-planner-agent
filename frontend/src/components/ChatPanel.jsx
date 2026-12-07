import { useState } from "react";
import RecommendationCard from "./RecommendationCard.jsx";

export default function ChatPanel({
  messages, proposals, eventChange, loading, confirming, onSend, onConfirmAction, cityMissing,
}) {
  const [draft, setDraft] = useState("");

  function handleSubmit(e) {
    e.preventDefault();
    const text = draft.trim();
    if (!text || loading || confirming) {
      return;
    }
    if (cityMissing) {
      document.getElementById("city-input")?.focus();
      return;
    }
    onSend(text);
    setDraft("");
  }

  return (
    <section className="panel chat-panel" aria-labelledby="chat-heading">
      <h2 id="chat-heading">Planning chat</h2>
      <p className="field-help">Completed conversations are restored when you reload this tab. Interrupted or expired chats start fresh.</p>
      <div className="messages" role="log" aria-labelledby="chat-heading">
        {messages.length === 0 && (
          <div className="chat-empty">
            <span className="calendar-icon" aria-hidden="true" />
            <p>Enter a city above and add at least two participants to plan a hangout, or ask to change a scheduled event.</p>
          </div>
        )}
        {messages.map((msg, idx) => (
          <div key={idx} className={`message ${msg.role}`}>
            <span className="message-role">{msg.role}</span>
            <p>{msg.content}</p>
          </div>
        ))}
      </div>

      {proposals.length > 0 && (
        <div className="proposals-grid">
          {proposals.map((proposal) => (
            <RecommendationCard
              key={proposal.proposal_id}
              proposal={proposal}
              onConfirm={() => onConfirmAction(proposal.proposal_id)}
              disabled={loading || confirming}
            />
          ))}
        </div>
      )}

      {eventChange && (
        <article className="proposal-card">
          <h3>{eventChange.kind === "cancel" ? "Cancel event" : "Reschedule event"}</h3>
          <p>{eventChange.title}</p>
          <p>Current time {eventChange.start_iso} to {eventChange.end_iso}</p>
          {eventChange.new_time_window && (
            <p>
              New time {eventChange.new_time_window.start_iso} to {eventChange.new_time_window.end_iso}
            </p>
          )}
          <button
            type="button"
            className="primary-btn"
            disabled={loading || confirming}
            onClick={() => onConfirmAction(eventChange.action_id)}
          >
            {eventChange.kind === "cancel" ? "Review cancellation" : "Review new time"}
          </button>
        </article>
      )}

      {cityMissing && <p className="field-help" role="status">Enter a city in the required field above before sending a message.</p>}
      <form className="chat-form" onSubmit={handleSubmit}>
        <input
          type="text"
          aria-label="Message the planning assistant"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          placeholder="e.g. Find a coffee shop or museum this weekend"
          disabled={loading || confirming}
        />
        <button className="primary-btn" type="submit" disabled={loading || confirming}>
          {loading ? "Planning…" : confirming ? "Confirming…" : "Send"}
        </button>
      </form>
    </section>
  );
}
