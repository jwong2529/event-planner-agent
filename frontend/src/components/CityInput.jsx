import { useEffect, useState } from "react";
import { fetchCitySuggestions } from "../api/client.js";

export default function CityInput({ value, onChange, disabled }) {
  const [open, setOpen] = useState(false);
  const [suggestions, setSuggestions] = useState([]);
  const [active, setActive] = useState(-1);
  const [status, setStatus] = useState("");

  useEffect(() => {
    setSuggestions([]);
    setActive(-1);
    setStatus("");
    if (!open || disabled || value.trim().length < 2) return;
    const controller = new AbortController();
    setStatus("Searching cities…");
    const timeout = setTimeout(async () => {
      try {
        const results = await fetchCitySuggestions(value.trim(), controller.signal);
        if (controller.signal.aborted) return;
        setSuggestions(results);
        setStatus(results.length ? "" : "No matching cities. Try the full city name.");
      } catch (error) {
        if (!controller.signal.aborted) setStatus(error.message || "City lookup is unavailable. Try again.");
      }
    }, 300);
    return () => { clearTimeout(timeout); controller.abort(); };
  }, [value, open, disabled]);

  function select(suggestion) {
    onChange(suggestion.label);
    setOpen(false);
    setSuggestions([]);
    setActive(-1);
  }

  function handleKeyDown(event) {
    if (event.key === "Escape") {
      setOpen(false);
      return;
    }
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      setOpen(true);
      if (suggestions.length) setActive((previous) => event.key === "ArrowDown"
        ? (previous + 1) % suggestions.length
        : (previous <= 0 ? suggestions.length - 1 : previous - 1));
    }
    if (event.key === "Enter" && open && active >= 0 && suggestions[active]) {
      event.preventDefault();
      select(suggestions[active]);
    }
  }

  return (
    <div className="field-group city-autocomplete">
      <label htmlFor="city-input">City <span className="field-required">Required</span></label>
      <input id="city-input" type="text" role="combobox" aria-autocomplete="list"
        aria-expanded={open && suggestions.length > 0} aria-controls="city-suggestions"
        aria-activedescendant={open && active >= 0 ? `city-option-${active}` : undefined}
        value={value} required disabled={disabled} autoComplete="off" maxLength={160}
        placeholder="Search for a city" onFocus={() => setOpen(true)} onBlur={() => setOpen(false)}
        onChange={(event) => { setSuggestions([]); setActive(-1); setOpen(true); onChange(event.target.value); }}
        onKeyDown={handleKeyDown} />
      {open && !disabled && (
        <>
          <ul id="city-suggestions" role="listbox" aria-label="City suggestions" className="city-suggestions" hidden={!suggestions.length}>
            {suggestions.map((suggestion, index) => (
              <li key={suggestion.label} id={`city-option-${index}`} role="option" aria-selected={index === active}
                onMouseDown={(event) => event.preventDefault()} onClick={() => select(suggestion)}>
                {suggestion.label}
              </li>
            ))}
          </ul>
          {status && <p className="field-help city-search-status" role="status">{status}</p>}
        </>
      )}
    </div>
  );
}
