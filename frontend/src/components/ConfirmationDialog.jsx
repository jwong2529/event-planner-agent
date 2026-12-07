import { useEffect, useRef } from "react";

export default function ConfirmationDialog({ title, confirmLabel, pending, error, onCancel, onConfirm, children }) {
  const dialog = useRef(null);

  useEffect(() => {
    const element = dialog.current;
    element.showModal();
    return () => element.close();
  }, []);

  return (
    <dialog ref={dialog} className="confirmation-dialog" aria-labelledby="confirmation-title"
      onCancel={(event) => { event.preventDefault(); if (!pending) onCancel(); }}>
      <h2 id="confirmation-title">{title}</h2>
      <div className="confirmation-details">{children}</div>
      {error && <p role="alert">{error}</p>}
      <div className="confirmation-actions">
        <button type="button" autoFocus disabled={pending} onClick={onCancel}>Go back</button>
        <button type="button" className="primary-btn" disabled={pending} onClick={onConfirm}>
          {pending ? "Applying change…" : confirmLabel}
        </button>
      </div>
    </dialog>
  );
}
