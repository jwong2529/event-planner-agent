import { useEffect, useRef, useState } from "react";
import {
  confirmChatAction,
  fetchCalendarSession,
  fetchScheduledEvents,
  fetchUsers,
  googleCalendarLoginUrl,
  importCalendarPreferences,
  streamChatMessage,
  updateUserPreferences,
} from "./api/client.js";
import AvailabilityPanel from "./components/AvailabilityPanel.jsx";
import ChatPanel from "./components/ChatPanel.jsx";
import ParticipantSelector from "./components/ParticipantSelector.jsx";
import PreferencesPanel from "./components/PreferencesPanel.jsx";
import ProgressSidebar from "./components/ProgressSidebar.jsx";
import ScheduledEventsPanel from "./components/ScheduledEventsPanel.jsx";

const SCHEDULED_EVENTS_KEY = "planner.scheduledEvents";
const CHAT_SESSION_KEY = "planner.chatSession";

function readChatSession() {
  const id = crypto.randomUUID();
  try {
    const saved = sessionStorage.getItem(CHAT_SESSION_KEY);
    if (saved) return saved;
    sessionStorage.setItem(CHAT_SESSION_KEY, id);
  } catch {
    // Chat can still run in this tab when storage is unavailable.
  }
  return id;
}

function readScheduledEvents() {
  try {
    const saved = JSON.parse(sessionStorage.getItem(SCHEDULED_EVENTS_KEY));
    return Array.isArray(saved) ? saved : [];
  } catch {
    return [];
  }
}

export default function App() {
  const [sessionId] = useState(readChatSession);
  const [city, setCity] = useState("");
  const [participants, setParticipants] = useState([]);
  const [profiles, setProfiles] = useState([]);
  const [messages, setMessages] = useState([]);
  const [chatResult, setChatResult] = useState(null);
  const [progress, setProgress] = useState(null);
  const [loading, setLoading] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const activeTurn = useRef(null);
  const [scheduledEvents, setScheduledEvents] = useState(readScheduledEvents);
  const [calendarSession, setCalendarSession] = useState(null);
  const [calendarError, setCalendarError] = useState("");
  const [historyStatus, setHistoryStatus] = useState(null);
  const [calendarConnection] = useState(
    () => new URLSearchParams(window.location.search).get("calendar_connection"),
  );
  const selection = JSON.stringify([city.trim(), [...participants].sort()]);
  const currentResult = chatResult?.selection === selection ? chatResult.data : null;
  const steps = progress?.selection === selection ? progress.steps : [];

  useEffect(() => () => activeTurn.current?.abort(), []);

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
    if (activeTurn.current || confirming) return;

    const controller = new AbortController();
    activeTurn.current = controller;
    setMessages((prev) => [...prev, { role: "user", content: text }]);
    setChatResult(null);
    setProgress({ selection, steps: [] });
    setLoading(true);
    try {
      const data = await streamChatMessage({
        session_id: sessionId,
        participant_ids: participants,
        city,
        message: text,
      }, {
        signal: controller.signal,
        onStep(step) {
          if (controller.signal.aborted) return;
          setProgress((previous) => {
            if (previous?.selection !== selection) return previous;
            const next = [...previous.steps];
            const index = next.findIndex((item) => item.step_id === step.step_id);
            if (index < 0) next.push(step);
            else next[index] = step;
            return { selection, steps: next };
          });
        },
      });
      if (controller.signal.aborted) return;
      setMessages((prev) => [...prev, { role: "assistant", content: data.reply }]);
      setChatResult({ selection, data });
      setProgress({ selection, steps: data.steps || [] });
    } catch (err) {
      if (controller.signal.aborted) return;
      setMessages((prev) => [
        ...prev,
        { role: "assistant", content: err.message },
      ]);
      setProgress((previous) => previous && ({
        ...previous,
        steps: previous.steps.map((step) => step.status === "running"
          ? { ...step, status: "error", detail: "Chat ended before this step finished." }
          : step),
      }));
    } finally {
      if (activeTurn.current === controller) {
        activeTurn.current = null;
        setLoading(false);
      }
    }
  }

  function changeSelection(setValue, value) {
    activeTurn.current?.abort();
    activeTurn.current = null;
    setLoading(false);
    setChatResult(null);
    setProgress(null);
    setValue(value);
  }

  async function handleConfirmAction(actionId) {
    if (!currentResult || confirming || loading) return;
    setConfirming(true);
    try {
      const result = await confirmChatAction(sessionId, actionId);
      saveScheduledEvent(result);
      setChatResult(null);
      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          content: `${result.title} was ${result.status}.`,
        },
      ]);
    } catch (err) {
      setMessages((prev) => [
        ...prev,
        { role: "assistant", content: err.message },
      ]);
    } finally {
      setConfirming(false);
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
          {calendarConnection === "unavailable" && <p role="status">Google Calendar is not configured on the backend.</p>}
          {calendarSession?.account && <p role="status">Connected as {calendarSession.account.email}</p>}
          {calendarConnection === "error" && <p role="alert">Couldn’t connect Google Calendar. Try again.</p>}
          {calendarError && <p role="alert">{calendarError}</p>}
        </div>
      </header>
      <ParticipantSelector
        participants={participants}
        onChange={(value) => changeSelection(setParticipants, value)}
        city={city}
        onCityChange={(value) => changeSelection(setCity, value)}
      />
      <main>
        <div className="main-grid">
          <ChatPanel
            messages={messages}
            proposals={currentResult?.proposals || []}
            eventChange={currentResult?.event_change}
            loading={loading}
            confirming={confirming}
            onSend={handleSend}
            onConfirmAction={handleConfirmAction}
          />
          <div className="sidebar-stack">
            <AvailabilityPanel participants={participants} />
            <ProgressSidebar steps={steps} loading={loading} />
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
