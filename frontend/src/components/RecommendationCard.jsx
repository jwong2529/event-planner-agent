export default function RecommendationCard({ proposal, onConfirm }) {
  return (
    <div className="proposal-card">
      <div className="proposal-header">
        <h3>{proposal.title}</h3>
        <span className="badge">{proposal.venue.neighborhood}</span>
      </div>
      <p className="proposal-meta">
        {proposal.time_window.start_iso} to {proposal.time_window.end_iso}
      </p>
      <p className="proposal-venue">
        <strong>{proposal.venue.name}</strong> ({proposal.venue.category})
      </p>
      <p className="proposal-weather">Weather: {proposal.weather_summary}</p>
      {proposal.rain_backup && (
        <p className="proposal-backup">
          Rain backup: {proposal.rain_backup.name} ({proposal.rain_backup.neighborhood})
        </p>
      )}
      <p className="proposal-rationale">{proposal.rationale}</p>
      <button type="button" className="primary-btn" onClick={() => onConfirm(proposal)}>
        Confirm & Send Invite
      </button>
    </div>
  );
}
