import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { formatTimeRange } from "../utils/timeFormat.js";
import RecommendationCard from "./RecommendationCard.jsx";

export default function ChatPanel({
  messages, proposals, eventChange, loading, confirming, onSend, onConfirmAction, onNewConversation,
  cityMissing, calendarRequired, calendarChecking, calendarUnavailable,
}) {
  const [draft, setDraft] = useState("");
  const connectionBlocked = calendarRequired || calendarChecking || calendarUnavailable;
  const conversation = useRef(null);
  const composerInput = useRef(null);
  const followLatest = useRef(true);

  useEffect(() => {
    if (followLatest.current && conversation.current) {
      conversation.current.scrollTop = conversation.current.scrollHeight;
    }
  }, [messages, proposals, eventChange, loading]);

  useLayoutEffect(() => {
    const input = composerInput.current;
    if (!input) return;
    input.style.height = "auto";
    input.style.height = `${Math.min(input.scrollHeight, 140)}px`;
  }, [draft]);

  function chooseExample(text) {
    setDraft(text);
    composerInput.current?.focus();
  }

  function handleSubmit(e) {
    e.preventDefault();
    const text = draft.trim();
    if (!text || loading || confirming || connectionBlocked) {
      return;
    }
    if (cityMissing) {
      document.getElementById("city-input")?.focus();
      return;
    }
    followLatest.current = true;
    onSend(text);
    setDraft("");
  }

  return (
    <section className="panel chat-panel" aria-labelledby="chat-heading">
      <header className="panel-heading">
        <h2 id="chat-heading">Planning chat</h2>
        <div className="chat-heading-actions">
          <button
            type="button"
            disabled={loading || confirming || messages.length === 0}
            onClick={onNewConversation}
          >
            New chat
          </button>
          <span className={`activity-badge ${loading ? "working" : ""}`}>{loading ? "Planning" : "Ready"}</span>
        </div>
      </header>
      <div className="conversation-scroll" ref={conversation} tabIndex={0} aria-label="Conversation and suggested plans"
        onScroll={(event) => {
          const element = event.currentTarget;
          followLatest.current = element.scrollHeight - element.scrollTop - element.clientHeight < 80;
        }}>
      <div className="messages" role="log" aria-labelledby="chat-heading">
        {messages.length === 0 && (
          <div className="chat-empty">
            <p>What do you have in mind? Start with an idea, a budget, or a day.</p>
            <div className="chat-starters" aria-label="Message ideas">
              {[
                ["Affordable dinner", "Find an affordable Thai restaurant this weekend."],
                ["Coffee this weekend", "Plan a coffee catch-up this weekend."],
                ["Something outdoors", "Find an outdoor activity for our group."],
              ].map(([label, text]) => (
                <button type="button" key={label} disabled={loading || confirming} onClick={() => chooseExample(text)}>{label}</button>
              ))}
            </div>
          </div>
        )}
        {messages.map((msg, idx) => (
          <div key={idx} className={`message ${msg.role}`}>
            <span className="message-role">{msg.role === "user" ? "You" : "Planner"}</span>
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
          <p>Current time: {formatTimeRange(eventChange.start_iso, eventChange.end_iso)}</p>
          {eventChange.new_time_window && (
            <p>
              New time: {formatTimeRange(eventChange.new_time_window.start_iso, eventChange.new_time_window.end_iso)}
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

      {loading && <p className="planning-note" role="status">Checking options for your group… See activity for details.</p>}
      </div>
      <div className="composer">
      {calendarChecking && <p className="field-help" role="status">Checking your calendar connection…</p>}
      {calendarUnavailable && <p className="field-help" role="alert">Couldn’t check your calendar connection. Reload the page to try again.</p>}
      {cityMissing && <p className="field-help" role="status">Enter a city in the required field above before sending a message.</p>}
      <form className="chat-form" onSubmit={handleSubmit}>
        <textarea
          ref={composerInput}
          rows={1}
          aria-label="Message the planning assistant"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          placeholder="What would you like to do?"
          onKeyDown={(event) => {
            if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
              event.preventDefault();
              event.currentTarget.form.requestSubmit();
            }
          }}
          disabled={loading || confirming}
        />
        <button className="primary-btn" type="submit" disabled={loading || confirming || connectionBlocked || !draft.trim()}>
          {loading ? "Planning…" : confirming ? "Confirming…" : "Send"}
        </button>
      </form>
      <p className="composer-hint">Enter to send · Shift + Enter for a new line</p>
      </div>
    </section>
  );
}
