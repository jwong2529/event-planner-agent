import { useState } from "react";
import CityInput from "./CityInput.jsx";

export default function ParticipantSelector({ participants, onChange, city, onCityChange, disabled }) {
  const [input, setInput] = useState("");

  function handleAdd(e) {
    e.preventDefault();
    const trimmed = input.trim();
    if (!trimmed || participants.includes(trimmed)) {
      return;
    }
    onChange([...participants, trimmed]);
    setInput("");
  }

  function handleRemove(id) {
    onChange(participants.filter((p) => p !== id));
  }

  return (
    <div className="panel participant-bar">
      <div className="setup-heading"><h2>Plan with your people</h2><span className="field-help">Choose a city and add your group</span></div>
      <CityInput value={city} onChange={onCityChange} disabled={disabled} />

      <form className="field-group" onSubmit={handleAdd}>
        <label htmlFor="participant-input">Add Participant</label>
        <div className="inline-row">
          <input
            id="participant-input"
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="user@example.com"
            disabled={disabled}
          />
          <button type="submit" disabled={disabled}>Add</button>
        </div>
      </form>

      <div className="chip-list">
        {participants.map((p) => (
          <span key={p} className="chip">
            {p}
            <button type="button" disabled={disabled} onClick={() => handleRemove(p)} aria-label={`Remove ${p}`}>
              x
            </button>
          </span>
        ))}
      </div>
    </div>
  );
}
