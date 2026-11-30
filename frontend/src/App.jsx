import { useState } from "react";
import { confirmProposal, sendChatMessage } from "./api/client.js";
import ChatPanel from "./components/ChatPanel.jsx";
import ParticipantSelector from "./components/ParticipantSelector.jsx";
import ProgressSidebar from "./components/ProgressSidebar.jsx";

export default function App() {
  const [sessionId] = useState(() => crypto.randomUUID());
  const [city, setCity] = useState("New York");
  const [participants, setParticipants] = useState(["alice@example.com", "bob@example.com"]);
  const [messages, setMessages] = useState([]);
  const [proposals, setProposals] = useState([]);
  const [steps, setSteps] = useState([]);
  const [loading, setLoading] = useState(false);

  async function handleSend(text) {
    if (participants.length < 2) {
      setMessages((prev) => [
        ...prev,
        { role: "assistant", content: "Please add at least 2 participants." },
      ]);
      return;
    }

    setMessages((prev) => [...prev, { role: "user", content: text }]);
    setLoading(true);
    try {
      const data = await sendChatMessage({
        session_id: sessionId,
        participant_ids: participants,
        city,
        message: text,
      });
      setMessages((prev) => [...prev, { role: "assistant", content: data.reply }]);
      setProposals(data.proposals || []);
      setSteps(data.steps || []);
    } catch (err) {
      setMessages((prev) => [
        ...prev,
        { role: "assistant", content: `Error: ${err.message}` },
      ]);
    } finally {
      setLoading(false);
    }
  }

  async function handleConfirmProposal(proposal) {
    try {
      const result = await confirmProposal({
        session_id: sessionId,
        proposal,
        participant_ids: participants,
      });
      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          content: `Confirmation submitted for ${proposal.title} (${result.status}).`,
        },
      ]);
    } catch (err) {
      setMessages((prev) => [
        ...prev,
        { role: "assistant", content: `Failed to confirm: ${err.message}` },
      ]);
    }
  }

  return (
    <div className="app-shell">
      <header className="app-header">
        <h1>AI Event Planner</h1>
      </header>
      <ParticipantSelector
        participants={participants}
        onChange={setParticipants}
        city={city}
        onCityChange={setCity}
      />
      <main className="main-grid">
        <ChatPanel
          messages={messages}
          proposals={proposals}
          loading={loading}
          onSend={handleSend}
          onConfirmProposal={handleConfirmProposal}
        />
        <ProgressSidebar steps={steps} />
      </main>
    </div>
  );
}
