import { useEffect, useState } from "react";
import {
  confirmProposal,
  fetchCalendarSession,
  fetchScheduledEvents,
  fetchUsers,
  googleCalendarLoginUrl,
  importCalendarPreferences,
  sendChatMessage,
  updateUserPreferences,
} from "./api/client.js";
import AvailabilityPanel from "./components/AvailabilityPanel.jsx";
import ChatPanel from "./components/ChatPanel.jsx";
import ParticipantSelector from "./components/ParticipantSelector.jsx";
import PreferencesPanel from "./components/PreferencesPanel.jsx";
import ProgressSidebar from "./components/ProgressSidebar.jsx";
import ScheduledEventsPanel from "./components/ScheduledEventsPanel.jsx";

const SCHEDULED_EVENTS_KEY = "planner.scheduledEvents";

function readScheduledEvents() {
  try {
    const saved = JSON.parse(sessionStorage.getItem(SCHEDULED_EVENTS_KEY));
    return Array.isArray(saved) ? saved : [];
  } catch {
    return [];
  }
}

export default function App() {
  const [sessionId] = useState(() => crypto.randomUUID());
  const [city, setCity] = useState("");
  const [participants, setParticipants] = useState([]);
  const [profiles, setProfiles] = useState([]);
  const [messages, setMessages] = useState([]);
  const [proposals, setProposals] = useState([]);
  const [steps, setSteps] = useState([]);
  const [loading, setLoading] = useState(false);
  const [scheduledEvents, setScheduledEvents] = useState(readScheduledEvents);
  const [calendarSession, setCalendarSession] = useState(null);
  const [calendarError, setCalendarError] = useState("");
  const [historyStatus, setHistoryStatus] = useState(null);
  const [calendarConnection] = useState(
    () => new URLSearchParams(window.location.search).get("calendar_connection"),
  );

  useEffect(() => {
    fetchUsers()
      .then(setProfiles)
      .catch(() => {});
  }, []);

  useEffect(() => {
    let active = true;
    async function loadCalendar() {
      try {
        const session = await fetchCalendarSession();
        const events = session.account ? await fetchScheduledEvents() : [];
        if (!active) return;
        if (session.enabled) setScheduledEvents(events);
        setCalendarSession(session);
        if (session.account) {
          setParticipants((current) => current.includes(session.account.email)
            ? current
            : [session.account.email, ...current]);
        }
      } catch (err) {
        if (active) setCalendarError(err.message);
      }
    }
    loadCalendar();
    return () => { active = false; };
  }, []);

  useEffect(() => {
    if (calendarConnection === null) return;
    const url = new URL(window.location.href);
    url.searchParams.delete("calendar_connection");
    window.history.replaceState(window.history.state, "", url);
  }, [calendarConnection]);

  useEffect(() => {
    if (calendarSession?.enabled !== false) return;
    try {
      sessionStorage.setItem(SCHEDULED_EVENTS_KEY, JSON.stringify(scheduledEvents));
    } catch {
      // Event controls still work when browser storage is unavailable.
    }
  }, [calendarSession, scheduledEvents]);

  function saveScheduledEvent(event) {
    setScheduledEvents((previous) => {
      if (!previous.some((saved) => saved.event_id === event.event_id)) {
        return [...previous, event];
      }
      return previous.map((saved) => saved.event_id === event.event_id ? event : saved);
    });
  }

  async function handleSaveProfile(profile) {
    const saved = await updateUserPreferences(profile.user_id, profile);
    saveProfile(saved);
  }

  function saveProfile(saved) {
    setProfiles((prev) => {
      const others = prev.filter((p) => p.user_id !== saved.user_id);
      return [...others, saved];
    });
  }

  async function handleImportHistory() {
    setHistoryStatus({ pending: true });
    try {
      saveProfile(await importCalendarPreferences());
      setHistoryStatus({ message: "Calendar history checked and preferences saved." });
    } catch (err) {
      setHistoryStatus({ message: err.message, error: true });
    }
  }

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
      saveScheduledEvent(result);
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
        <div>
          <h1>Event Planner</h1>
          <p>Find a time and place for your group.</p>
        </div>
        <div className="calendar-connection">
          <a className="calendar-link" href={googleCalendarLoginUrl}>
            <span className="calendar-icon" aria-hidden="true" />
            {calendarSession?.account ? "Switch Google account" : "Connect Google Calendar"}
          </a>
          {calendarConnection === "unavailable" && <p role="status">Google Calendar connection is coming soon.</p>}
          {calendarSession?.account && <p role="status">Connected as {calendarSession.account.email}</p>}
          {calendarConnection === "error" && <p role="alert">Couldn’t connect Google Calendar. Try again.</p>}
          {calendarError && <p role="alert">{calendarError}</p>}
        </div>
      </header>
      <ParticipantSelector
        participants={participants}
        onChange={setParticipants}
        city={city}
        onCityChange={setCity}
      />
      <main>
        <div className="main-grid">
          <ChatPanel
            messages={messages}
            proposals={proposals}
            loading={loading}
            onSend={handleSend}
            onConfirmProposal={handleConfirmProposal}
          />
          <div className="sidebar-stack">
            <AvailabilityPanel participants={participants} />
            <ProgressSidebar steps={steps} />
            <PreferencesPanel
              profiles={profiles}
              participants={participants}
              onSaveProfile={handleSaveProfile}
              calendarAccount={calendarSession?.account}
              onImportHistory={handleImportHistory}
              historyStatus={historyStatus}
            />
          </div>
        </div>
        <ScheduledEventsPanel events={calendarSession ? scheduledEvents : []} onUpdate={saveScheduledEvent} />
      </main>
    </div>
  );
}
