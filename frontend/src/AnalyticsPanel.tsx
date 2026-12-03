import type { DeviceAnalytics, DeviceStatus, DeviceType } from './types'

export type AnalyticsState =
  | { kind: 'loading' }
  | { kind: 'error'; message: string }
  | { kind: 'ready'; data: DeviceAnalytics }

const TYPES: DeviceType[] = ['router', 'switch', 'server']

function countFor(data: DeviceAnalytics, type: DeviceType, status: DeviceStatus): number {
  return data.by_type_and_status
    .filter((row) => row.device_type === type && row.status === status)
    .reduce((sum, row) => sum + row.count, 0)
}

function formatTime(iso: string): string {
  const date = new Date(iso)
  return Number.isNaN(date.getTime()) ? iso : date.toLocaleString()
}

interface Props {
  state: AnalyticsState
  onRetry: () => void
}

export default function AnalyticsPanel({ state, onRetry }: Props) {
  if (state.kind === 'loading') {
    return <p className="message" role="status">Loading analytics…</p>
  }
  if (state.kind === 'error') {
    return (
      <p className="message error" role="alert">
        Could not load analytics: {state.message}
        <button type="button" onClick={onRetry}>Retry</button>
      </p>
    )
  }

  const { data } = state
  const maxTotal = Math.max(
    1,
    ...TYPES.map((t) => countFor(data, t, 'online') + countFor(data, t, 'offline')),
  )

  return (
    <div className="analytics">
      <section className="panel" aria-labelledby="device-analytics-title">
        <h2 id="device-analytics-title">Device Analytics</h2>
        {data.devices.total === 0 ? (
          <p className="empty-note" role="status">No devices to analyse yet.</p>
        ) : (
          <>
            <ul className="legend" aria-hidden="true">
              <li className="online">Online</li>
              <li className="offline">Offline</li>
            </ul>
            {TYPES.map((type) => {
              const online = countFor(data, type, 'online')
              const offline = countFor(data, type, 'offline')
              return (
                <div className="bar-row" key={type}>
                  <span className="bar-label">{type}</span>
                  <div
                    className="bar-track"
                    role="img"
                    aria-label={`${type}: ${online} online, ${offline} offline`}
                  >
                    <div className="bar-seg online" style={{ width: `${(online / maxTotal) * 100}%` }} />
                    <div className="bar-seg offline" style={{ width: `${(offline / maxTotal) * 100}%` }} />
                  </div>
                  <span className="bar-values">{online} on / {offline} off</span>
                </div>
              )
            })}
          </>
        )}
      </section>

      <section className="panel" aria-labelledby="alert-analytics-title">
        <h2 id="alert-analytics-title">Alert Analytics</h2>
        <div className="alert-cards">
          <div className="card">
            <h3 className="card-title">Total Alerts</h3>
            <p>{data.total_alerts}</p>
          </div>
          <div className="card">
            <h3 className="card-title">Repeated-Alert Devices</h3>
            <p>{data.repeated_alert_devices.length}</p>
          </div>
        </div>

        <h3>Repeated alerts</h3>
        {data.repeated_alert_devices.length === 0 ? (
          <p className="empty-note" role="status">No devices have repeated alerts.</p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th scope="col">Device ID</th>
                  <th scope="col">Name</th>
                  <th scope="col">Alerts</th>
                </tr>
              </thead>
              <tbody>
                {data.repeated_alert_devices.map((d) => (
                  <tr key={d.device_id}>
                    <td>{d.device_id}</td>
                    <td>{d.name}</td>
                    <td>{d.alert_count}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        <h3>Latest alerts</h3>
        {data.latest_alerts.length === 0 ? (
          <p className="empty-note" role="status">No alerts recorded yet.</p>
        ) : (
          <ul className="latest-list">
            {data.latest_alerts.map((a) => (
              <li key={`${a.device_id}-${a.timestamp}`}>
                <strong>{a.device_name}</strong>
                <span>{a.message}</span>
                <time dateTime={a.timestamp}>{formatTime(a.timestamp)}</time>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  )
}
