import { useState } from "react";
import RecommendationCard from "./RecommendationCard.jsx";

export default function ChatPanel({ messages, proposals, loading, onSend, onConfirmProposal }) {
  const [draft, setDraft] = useState("");

  function handleSubmit(e) {
    e.preventDefault();
    const text = draft.trim();
    if (!text || loading) {
      return;
    }
    onSend(text);
    setDraft("");
  }

  return (
    <section className="panel chat-panel" aria-labelledby="chat-heading">
      <h2 id="chat-heading">Planning chat</h2>
      <div className="messages" role="log" aria-labelledby="chat-heading">
        {messages.length === 0 && (
          <div className="chat-empty">
            <span className="calendar-icon" aria-hidden="true" />
            <p>Add at least two participants, then describe what you’d like to do.</p>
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
              onConfirm={onConfirmProposal}
            />
          ))}
        </div>
      )}

      <form className="chat-form" onSubmit={handleSubmit}>
        <input
          type="text"
          aria-label="Message the planning assistant"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          placeholder="e.g. Find a coffee shop or museum this weekend"
          disabled={loading}
        />
        <button className="primary-btn" type="submit" disabled={loading}>
          {loading ? "Planning..." : "Send"}
        </button>
      </form>
    </section>
  );
}
