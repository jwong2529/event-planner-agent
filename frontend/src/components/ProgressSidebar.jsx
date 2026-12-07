const statusLabels = { running: "In progress", completed: "Complete", error: "Couldn’t complete" };

export default function ProgressSidebar({ steps, loading }) {
  const completed = steps.filter((step) => step.status === "completed").length;
  const errors = steps.filter((step) => step.status === "error").length;
  const current = [...steps].reverse().find((step) => step.status === "running");
  return (
    <aside className="panel progress-sidebar" aria-labelledby="activity-heading">
      <header className="panel-heading">
        <h2 id="activity-heading">Agent activity</h2>
        <span className={`activity-badge ${loading ? "working" : errors ? "has-errors" : ""}`}>
          {loading ? "Working" : errors ? "Needs attention" : steps.length ? "Finished" : "Ready"}
        </span>
      </header>
      {steps.length > 0 && <div className="activity-summary" role="status">
        <p>{loading ? current?.step || "Preparing the next step" : `${completed} of ${steps.length} steps completed`}</p>
        {errors > 0 && <span>{errors} {errors === 1 ? "step needs" : "steps need"} attention</span>}
      </div>}
      {steps.length === 0 ? (
        <p className="empty-state" role="status">
          {loading ? "Starting planning…" : "Tool calls and agent actions will appear here."}
        </p>
      ) : (
        <ul className="step-list" tabIndex={0} aria-label="Agent activity history, newest first">
          {[...steps].reverse().map((item) => (
            <li key={item.step_id} className={`step-item ${item.status}`}>
              <div className="step-title">
                <span className="step-name">{item.step}</span>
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
