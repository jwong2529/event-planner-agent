import { useEffect, useState } from "react";

function splitCsv(value) {
  return value
    .split(",")
    .map((item) => item.trim())
    .filter(Boolean);
}

export default function PreferencesPanel({
  profiles, participants, onSaveProfile, calendarAccount, onImportHistory, historyStatus,
}) {
  const [email, setEmail] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [budget, setBudget] = useState("");
  const [liked, setLiked] = useState("");
  const [disliked, setDisliked] = useState("");
  const [neighborhoods, setNeighborhoods] = useState("");
  const [dietary, setDietary] = useState("");
  const [status, setStatus] = useState("");

  const matchingProfiles = profiles.filter(
    (p) => participants.includes(p.user_id) || participants.includes(p.email)
  );

  const activeProfile = calendarAccount
    ? profiles.find((p) => p.user_id === calendarAccount.user_id || p.email === calendarAccount.email)
    : profiles.find((p) => p.email === email.trim());

  useEffect(() => {
    if (!activeProfile) {
      return;
    }
    if (!calendarAccount) {
      setDisplayName(activeProfile.display_name || "");
    }
    setBudget(activeProfile.budget_preference || "");
    setLiked((activeProfile.liked_activities || []).join(", "));
    setDisliked((activeProfile.disliked_activities || []).join(", "));
    setNeighborhoods((activeProfile.preferred_neighborhoods || []).join(", "));
    setDietary((activeProfile.dietary_restrictions || []).join(", "));
  }, [activeProfile, calendarAccount]);

  async function handleSubmit(e) {
    e.preventDefault();
    setStatus("Saving...");
    const trimmedEmail = email.trim();
    const resolvedUserId = calendarAccount
      ? calendarAccount.user_id
      : (activeProfile?.user_id || trimmedEmail);
    const resolvedEmail = calendarAccount ? calendarAccount.email : trimmedEmail;
    const resolvedDisplayName = calendarAccount ? calendarAccount.display_name : displayName.trim();

    try {
      await onSaveProfile({
        user_id: resolvedUserId,
        email: resolvedEmail,
        display_name: resolvedDisplayName,
        budget_preference: budget || null,
        liked_activities: splitCsv(liked),
        disliked_activities: splitCsv(disliked),
        preferred_neighborhoods: splitCsv(neighborhoods),
        dietary_restrictions: splitCsv(dietary),
      });
      setStatus("Saved.");
    } catch (err) {
      setStatus(`Error: ${err.message}`);
    }
  }

  return (
    <details className="panel preferences-panel">
      <summary>Participant preferences</summary>

      {calendarAccount && (
        <div className="history-import">
          <p>Use activity labels from your last 90 days to update your preferences.</p>
          <button type="button" disabled={historyStatus?.pending} onClick={onImportHistory}>
            {historyStatus?.pending ? "Importing…" : "Import Calendar preferences"}
          </button>
          {historyStatus?.message && (
            <p role={historyStatus.error ? "alert" : "status"}>{historyStatus.message}</p>
          )}
        </div>
      )}

      {matchingProfiles.length === 0 ? (
        <p className="empty-state">No saved preferences for selected participants yet.</p>
      ) : (
        <ul>
          {matchingProfiles.map((profile) => (
            <li key={profile.user_id}>
              <strong>{profile.display_name}</strong> ({profile.email})
              <div>Likes: {profile.liked_activities.join(", ") || "None"}</div>
              <div>Dislikes: {profile.disliked_activities.join(", ") || "None"}</div>
              <div>Neighborhoods: {profile.preferred_neighborhoods.join(", ") || "Any"}</div>
              <div>Dietary: {profile.dietary_restrictions.join(", ") || "None"}</div>
              <div>Budget: {profile.budget_preference || "Any"}</div>
            </li>
          ))}
        </ul>
      )}

      <form onSubmit={handleSubmit}>
        <h3>Save / Update Preferences</h3>
        {!calendarAccount && (
          <>
            <div>
              <label htmlFor="pref-email">Email</label>
              <input
                id="pref-email"
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
              />
            </div>
            <div>
              <label htmlFor="pref-name">Display Name</label>
              <input
                id="pref-name"
                type="text"
                value={displayName}
                onChange={(e) => setDisplayName(e.target.value)}
                required
              />
            </div>
          </>
        )}
        <div>
          <label htmlFor="pref-budget">Budget</label>
          <select
            id="pref-budget"
            value={budget}
            onChange={(e) => setBudget(e.target.value)}
          >
            <option value="">Any</option>
            <option value="$">$</option>
            <option value="$$">$$</option>
            <option value="$$$">$$$</option>
          </select>
        </div>
        <div>
          <label htmlFor="pref-liked">Liked Activities (comma-separated)</label>
          <input
            id="pref-liked"
            type="text"
            value={liked}
            onChange={(e) => setLiked(e.target.value)}
          />
        </div>
        <div>
          <label htmlFor="pref-disliked">Disliked Activities (comma-separated)</label>
          <input
            id="pref-disliked"
            type="text"
            value={disliked}
            onChange={(e) => setDisliked(e.target.value)}
          />
        </div>
        <div>
          <label htmlFor="pref-neighborhoods">Preferred Neighborhoods (comma-separated)</label>
          <input
            id="pref-neighborhoods"
            type="text"
            value={neighborhoods}
            onChange={(e) => setNeighborhoods(e.target.value)}
          />
        </div>
        <div>
          <label htmlFor="pref-dietary">Dietary Restrictions (comma-separated)</label>
          <input
            id="pref-dietary"
            type="text"
            value={dietary}
            onChange={(e) => setDietary(e.target.value)}
          />
        </div>
        <button type="submit">Save Preferences</button>
        {status && <span> {status}</span>}
      </form>
    </details>
  );
}
