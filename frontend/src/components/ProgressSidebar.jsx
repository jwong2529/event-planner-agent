const statusLabels = { running: "In progress", completed: "Complete", error: "Couldn’t complete" };

export default function ProgressSidebar({ steps, loading }) {
  return (
    <aside className="panel progress-sidebar">
      <h2>Agent Progress</h2>
      {steps.length === 0 ? (
        <p className="empty-state" role="status">
          {loading ? "Starting planning…" : "Tool calls and agent actions will appear here."}
        </p>
      ) : (
        <ul className="step-list" aria-live="polite">
          {steps.map((item) => (
            <li key={item.step_id} className={`step-item ${item.status}`}>
              <div className="step-title">
                <span>{item.step}</span>
                <span className="step-status">{statusLabels[item.status]}</span>
              </div>
              <p className="step-detail">{item.detail}</p>
              {item.tool_result != null && (
                <details className="tool-result">
                  <summary>View tool result</summary>
                  <pre tabIndex={0} aria-label={`Tool result for ${item.step}`}>
                    {JSON.stringify(item.tool_result, null, 2)}
                  </pre>
                </details>
              )}
            </li>
          ))}
        </ul>
      )}
    </aside>
  );
}
