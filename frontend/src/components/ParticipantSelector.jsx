import { useState } from "react";

export default function ParticipantSelector({ participants, onChange, city, onCityChange }) {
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
      <div className="field-group">
        <label htmlFor="city-input">City</label>
        <input
          id="city-input"
          type="text"
          value={city}
          onChange={(e) => onCityChange(e.target.value)}
          placeholder="New York"
        />
      </div>

      <form className="field-group" onSubmit={handleAdd}>
        <label htmlFor="participant-input">Add Participant</label>
        <div className="inline-row">
          <input
            id="participant-input"
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="user@example.com"
          />
          <button type="submit">Add</button>
        </div>
      </form>

      <div className="chip-list">
        {participants.map((p) => (
          <span key={p} className="chip">
            {p}
            <button type="button" onClick={() => handleRemove(p)} aria-label={`Remove ${p}`}>
              x
            </button>
          </span>
        ))}
      </div>
    </div>
  );
}
