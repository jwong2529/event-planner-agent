import { formatTimeRange } from "../utils/timeFormat.js";

export default function RecommendationCard({ proposal, onConfirm, disabled = false }) {
  const { venue, rain_backup: rainBackup } = proposal;
  const settingLabel = venue.is_outdoor ? "Outdoor" : "Indoor";

  return (
    <div className="proposal-card">
      <div className="proposal-header">
        <h3>{proposal.title}</h3>
        <span className="badge">{venue.neighborhood}</span>
      </div>
      <p className="proposal-meta">
        {formatTimeRange(proposal.time_window.start_iso, proposal.time_window.end_iso)}
      </p>
      <p className="proposal-venue">
        <strong>{venue.name}</strong> ({venue.category}, {settingLabel})
        {venue.rating !== null && venue.rating !== undefined && ` | Rating: ${venue.rating}`}
        {venue.price_level && ` | Price: ${venue.price_level}`}
      </p>
      {venue.address && <p className="proposal-address">Address: {venue.address}</p>}
      <p className="proposal-weather">Weather: {proposal.weather_summary}</p>
      {rainBackup && (
        <p className="proposal-backup">
          Indoor backup: {rainBackup.name} ({rainBackup.category}, {rainBackup.neighborhood})
          {rainBackup.address && ` — ${rainBackup.address}`}
        </p>
      )}
      <p className="proposal-rationale">{proposal.rationale}</p>
      <button type="button" className="primary-btn" disabled={disabled} onClick={() => onConfirm(proposal)}>
        Review plan
      </button>
    </div>
  );
}
