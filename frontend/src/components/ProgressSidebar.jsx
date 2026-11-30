export default function ProgressSidebar({ steps }) {
  return (
    <aside className="panel progress-sidebar">
      <h2>Agent Progress</h2>
      {steps.length === 0 ? (
        <p className="empty-state">Tool calls and agent actions will appear here.</p>
      ) : (
        <ul className="step-list">
          {steps.map((item, idx) => (
            <li key={idx} className={`step-item ${item.status}`}>
              <div className="step-title">
                <span>{item.step}</span>
                {item.tool_name && <code>{item.tool_name}</code>}
              </div>
              <p className="step-detail">{item.detail}</p>
            </li>
          ))}
        </ul>
      )}
    </aside>
  );
}
