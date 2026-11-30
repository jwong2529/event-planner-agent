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
    <section className="panel chat-panel">
      <div className="messages">
        {messages.length === 0 && (
          <p className="empty-state">
            Add at least 2 participants and ask to plan, reschedule, or cancel a hangout.
          </p>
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
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          placeholder="e.g. Find a coffee shop or museum this weekend"
          disabled={loading}
        />
        <button type="submit" disabled={loading}>
          {loading ? "Planning..." : "Send"}
        </button>
      </form>
    </section>
  );
}
