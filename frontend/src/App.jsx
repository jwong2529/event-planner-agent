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
import ConfirmationDialog from "./components/ConfirmationDialog.jsx";
import { readChatState, saveChatState } from "./state/chatSession.js";
import { formatTimeRange } from "./utils/timeFormat.js";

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
  const [sessionId, setSessionId] = useState(() => crypto.randomUUID());
  const [city, setCity] = useState("");
  const [participants, setParticipants] = useState([]);
  const [profiles, setProfiles] = useState([]);
  const [messages, setMessages] = useState([]);
  const [chatResult, setChatResult] = useState(null);
  const [progress, setProgress] = useState(null);
  const [loading, setLoading] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [reviewAction, setReviewAction] = useState(null);
  const [confirmationError, setConfirmationError] = useState("");
  const confirmationLock = useRef(false);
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
    if (!calendarSession) return;
    const accountId = calendarSession.enabled ? (calendarSession.account?.user_id ?? null) : "local";
    try {
      saveChatState(window.sessionStorage, {
        accountId, sessionId, city, participants, messages, chatResult, pending: loading || confirming,
      });
    } catch {}
  }, [calendarSession, sessionId, city, participants, messages, chatResult, loading, confirming]);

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
        if (!active) return;
        const accountId = session.enabled ? (session.account?.user_id ?? null) : "local";
        let restored;
        try {
          restored = readChatState(window.sessionStorage, accountId);
        } catch {
          restored = readChatState(null, accountId);
        }
        setSessionId(restored.sessionId);
        setCity(restored.city);
        setMessages(restored.messages);
        setChatResult(restored.chatResult);
        setProgress(restored.chatResult
          ? { selection: restored.chatResult.selection, steps: restored.chatResult.data.steps || [] }
          : null);
        setParticipants(
          session.account && !restored.participants.includes(session.account.email)
            ? [session.account.email, ...restored.participants]
            : restored.participants,
        );
        setCalendarSession(session);
        const events = session.account ? await fetchScheduledEvents() : [];
        if (active && session.enabled) setScheduledEvents(events);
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
    if (activeTurn.current || confirming || reviewAction || !calendarSession
      || (calendarSession.enabled && !calendarSession.account)) return;
    if (!city.trim()) {
      document.getElementById("city-input")?.focus();
      return;
    }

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
      if (err.status === 401) setCalendarSession((previous) => ({ ...previous, enabled: true, account: null }));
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
    setReviewAction(null);
    setValue(value);
  }

  function handleNewConversation() {
    if (confirming || reviewAction) return;
    activeTurn.current?.abort();
    activeTurn.current = null;
    setLoading(false);
    setSessionId(crypto.randomUUID());
    setMessages([]);
    setChatResult(null);
    setProgress(null);
    setReviewAction(null);
    setConfirmationError("");
  }

  function reviewCalendarAction(actionId) {
    if (!currentResult || confirming || loading) return;
    const proposal = currentResult.proposals?.find((item) => item.proposal_id === actionId);
    const change = currentResult.event_change;
    if (!proposal && change?.action_id !== actionId) return;
    setConfirmationError("");
    setReviewAction(proposal ? { actionId, kind: "create", title: proposal.title, venue: proposal.venue.name, slot: proposal.time_window }
      : { actionId, kind: change.kind, title: change.title, slot: change.new_time_window || change, previous: change });
  }

  async function handleConfirmAction() {
    if (!currentResult || !reviewAction || confirmationLock.current || loading) return;
    confirmationLock.current = true;
    setConfirming(true);
    setConfirmationError("");
    try {
      const result = await confirmChatAction(sessionId, reviewAction.actionId);
      saveScheduledEvent(result);
      setReviewAction(null);
      setChatResult(null);
      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          content: `${result.title} was ${result.status}.`,
        },
      ]);
    } catch (err) {
      setConfirmationError(err.message);
    } finally {
      confirmationLock.current = false;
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
        disabled={confirming || Boolean(reviewAction)}
        onChange={(value) => changeSelection(setParticipants, value)}
        city={city}
        onCityChange={(value) => changeSelection(setCity, value)}
      />
      {reviewAction && (
        <ConfirmationDialog
          title={reviewAction.kind === "create" ? "Confirm this plan?" : reviewAction.kind === "cancel" ? "Cancel this event?" : "Confirm the new time?"}
          confirmLabel={reviewAction.kind === "create" ? "Confirm and create event" : reviewAction.kind === "cancel" ? "Confirm cancellation" : "Confirm reschedule"}
          pending={confirming} error={confirmationError}
          onCancel={() => setReviewAction(null)} onConfirm={handleConfirmAction}>
          <h3>{reviewAction.title}</h3>
          {reviewAction.venue && <p>{reviewAction.venue}</p>}
          {reviewAction.kind === "reschedule" && <p>Current time: {formatTimeRange(reviewAction.previous.start_iso, reviewAction.previous.end_iso)}</p>}
          <p>{reviewAction.kind === "reschedule" ? "New time: " : "Time: "}{formatTimeRange(reviewAction.slot.start_iso, reviewAction.slot.end_iso)}</p>
          <p>Times shown in {Intl.DateTimeFormat().resolvedOptions().timeZone}.</p>
          <p>Participants: {participants.join(", ")}</p>
          <p>{calendarSession?.account ? "Confirming will update Google Calendar and notify the participants." : "Confirming will update the events saved in this app."}</p>
        </ConfirmationDialog>
      )}
      <main>
        <div className="main-grid">
          <div className="planning-column">
          <ChatPanel
            messages={messages}
            proposals={currentResult?.proposals || []}
            eventChange={currentResult?.event_change}
            loading={loading}
            confirming={confirming}
            calendarRequired={Boolean(calendarSession?.enabled && !calendarSession.account)}
            calendarChecking={!calendarSession && !calendarError}
            calendarUnavailable={!calendarSession && Boolean(calendarError)}
            onSend={handleSend}
            onConfirmAction={reviewCalendarAction}
            onNewConversation={handleNewConversation}
            cityMissing={!city.trim()}
          />
          <ScheduledEventsPanel events={calendarSession ? scheduledEvents : []} onUpdate={saveScheduledEvent} />
          </div>
          <div className="sidebar-stack">
            <ProgressSidebar steps={steps} loading={loading} />
            <AvailabilityPanel participants={participants} />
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
      </main>
    </div>
  );
}
