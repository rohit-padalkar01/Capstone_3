import { useCallback, useEffect, useState } from 'react'
import { fetchDeviceAnalytics, fetchDevices } from './api'
import AnalyticsPanel, { type AnalyticsState } from './AnalyticsPanel'
import DeviceForm from './DeviceForm'
import type { Device, DeviceStatus, DeviceType } from './types'

type LoadState =
  | { kind: 'loading' }
  | { kind: 'error'; message: string }
  | { kind: 'ready'; devices: Device[] }

interface Filters {
  search: string
  status: DeviceStatus | ''
  deviceType: DeviceType | ''
}

const NO_FILTERS: Filters = { search: '', status: '', deviceType: '' }
const SEARCH_DEBOUNCE_MS = 300

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : 'Unable to load devices'
}

function App() {
  const [summary, setSummary] = useState<LoadState>({ kind: 'loading' })
  const [rows, setRows] = useState<LoadState>({ kind: 'loading' })
  const [analytics, setAnalytics] = useState<AnalyticsState>({ kind: 'loading' })
  const [refreshing, setRefreshing] = useState(false)
  const [attempt, setAttempt] = useState(0)
  const [filters, setFilters] = useState<Filters>(NO_FILTERS)
  const [appliedSearch, setAppliedSearch] = useState('')
  const [showForm, setShowForm] = useState(false)
  const [notice, setNotice] = useState<string | null>(null)

  useEffect(() => {
    const timer = window.setTimeout(() => setAppliedSearch(filters.search), SEARCH_DEBOUNCE_MS)
    return () => window.clearTimeout(timer)
  }, [filters.search])

  // Summary cards always reflect the full, unfiltered inventory.
  useEffect(() => {
    const controller = new AbortController()
    fetchDevices({}, controller.signal)
      .then((devices) => setSummary({ kind: 'ready', devices }))
      .catch((error: unknown) => {
        if (!controller.signal.aborted) setSummary({ kind: 'error', message: errorMessage(error) })
      })
    return () => controller.abort()
  }, [attempt])

  // Analytics come straight from GET /analytics/devices and ignore the table filters.
  useEffect(() => {
    const controller = new AbortController()
    fetchDeviceAnalytics(controller.signal)
      .then((data) => setAnalytics({ kind: 'ready', data }))
      .catch((error: unknown) => {
        if (!controller.signal.aborted) {
          setAnalytics({ kind: 'error', message: error instanceof Error ? error.message : 'Unable to load analytics' })
        }
      })
    return () => controller.abort()
  }, [attempt])

  // The table is filtered by the backend through query parameters.
  useEffect(() => {
    const controller = new AbortController()
    setRefreshing(true)
    fetchDevices(
      { search: appliedSearch, status: filters.status, device_type: filters.deviceType },
      controller.signal,
    )
      .then((devices) => {
        setRows({ kind: 'ready', devices })
        setRefreshing(false)
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return
        setRows({ kind: 'error', message: errorMessage(error) })
        setRefreshing(false)
      })
    return () => controller.abort()
  }, [appliedSearch, filters.status, filters.deviceType, attempt])

  const retry = useCallback(() => {
    setSummary({ kind: 'loading' })
    setRows({ kind: 'loading' })
    setAnalytics({ kind: 'loading' })
    setAttempt((n) => n + 1)
  }, [])

  const handleCreated = useCallback((device: Device) => {
    setShowForm(false)
    setNotice(`Device "${device.name}" was registered successfully.`)
    setAttempt((n) => n + 1)
  }, [])

  const clearFilters = useCallback(() => {
    setFilters(NO_FILTERS)
    setAppliedSearch('')
  }, [])

  const hasFilters = filters.search !== '' || filters.status !== '' || filters.deviceType !== ''

  return (
    <main className="dashboard">
      <header className="page-header">
        <div>
          <h1>NetPulse</h1>
          <p className="subtitle">Network device dashboard</p>
        </div>
        {!showForm && (
          <button type="button" className="btn primary" onClick={() => { setNotice(null); setShowForm(true) }}>
            Add Device
          </button>
        )}
      </header>
      {notice && <p className="message success" role="status">{notice}</p>}
      {showForm && <DeviceForm onCreated={handleCreated} onCancel={() => setShowForm(false)} />}
      {summary.kind === 'loading' && (
        <p className="message" role="status">Loading devices…</p>
      )}
      {summary.kind === 'error' && (
        <p className="message error" role="alert">
          Could not load devices: {summary.message}
          <button type="button" onClick={retry}>Retry</button>
        </p>
      )}
      {summary.kind === 'ready' && (
        <>
          <SummaryCards devices={summary.devices} />
          {summary.devices.length === 0 ? (
            <p className="message" role="status">No devices found.</p>
          ) : (
            <>
              <FilterBar
                filters={filters}
                hasFilters={hasFilters}
                onChange={setFilters}
                onClear={clearFilters}
              />
              <Inventory rows={rows} refreshing={refreshing} hasFilters={hasFilters} onRetry={retry} onClear={clearFilters} />
            </>
          )}
        </>
      )}
      <AnalyticsPanel state={analytics} onRetry={retry} />
    </main>
  )
}

function SummaryCards({ devices }: { devices: Device[] }) {
  const online = devices.filter((d) => d.status === 'online').length
  const offline = devices.filter((d) => d.status === 'offline').length

  return (
    <section className="cards" aria-label="Device summary">
      <div className="card">
        <h2>Total Devices</h2>
        <p>{devices.length}</p>
      </div>
      <div className="card online">
        <h2>Online Devices</h2>
        <p>{online}</p>
      </div>
      <div className="card offline">
        <h2>Offline Devices</h2>
        <p>{offline}</p>
      </div>
    </section>
  )
}

interface FilterBarProps {
  filters: Filters
  hasFilters: boolean
  onChange: (filters: Filters) => void
  onClear: () => void
}

function FilterBar({ filters, hasFilters, onChange, onClear }: FilterBarProps) {
  return (
    <form className="filter-bar" role="search" aria-label="Filter devices" onSubmit={(e) => e.preventDefault()}>
      <div className="field grow">
        <label htmlFor="filter-search">Search</label>
        <input
          id="filter-search"
          type="search"
          placeholder="Search by ID, name or IP address"
          value={filters.search}
          onChange={(e) => onChange({ ...filters, search: e.target.value })}
          autoComplete="off"
        />
      </div>
      <div className="field">
        <label htmlFor="filter-status">Status</label>
        <select
          id="filter-status"
          value={filters.status}
          onChange={(e) => onChange({ ...filters, status: e.target.value as DeviceStatus | '' })}
        >
          <option value="">All</option>
          <option value="online">Online</option>
          <option value="offline">Offline</option>
        </select>
      </div>
      <div className="field">
        <label htmlFor="filter-type">Device type</label>
        <select
          id="filter-type"
          value={filters.deviceType}
          onChange={(e) => onChange({ ...filters, deviceType: e.target.value as DeviceType | '' })}
        >
          <option value="">All</option>
          <option value="router">Router</option>
          <option value="switch">Switch</option>
          <option value="server">Server</option>
        </select>
      </div>
      <button type="button" className="btn" onClick={onClear} disabled={!hasFilters}>
        Clear Filters
      </button>
    </form>
  )
}

interface InventoryProps {
  rows: LoadState
  refreshing: boolean
  hasFilters: boolean
  onRetry: () => void
  onClear: () => void
}

function Inventory({ rows, refreshing, hasFilters, onRetry, onClear }: InventoryProps) {
  if (rows.kind === 'loading') {
    return <p className="message" role="status">Loading devices…</p>
  }
  if (rows.kind === 'error') {
    return (
      <p className="message error" role="alert">
        Could not load devices: {rows.message}
        <button type="button" onClick={onRetry}>Retry</button>
      </p>
    )
  }
  if (rows.devices.length === 0) {
    return (
      <p className="message" role="status">
        {hasFilters ? 'No devices match your search or filters.' : 'No devices found.'}
        {hasFilters && <button type="button" onClick={onClear}>Clear Filters</button>}
      </p>
    )
  }

  return (
    <div className={`table-wrap${refreshing ? ' refreshing' : ''}`} aria-busy={refreshing}>
      <table>
        <caption>
          Device inventory
          <span className="result-count" role="status">
            {hasFilters ? ` — ${rows.devices.length} matching` : ''}
          </span>
        </caption>
        <thead>
          <tr>
            <th scope="col">ID</th>
            <th scope="col">Name</th>
            <th scope="col">Type</th>
            <th scope="col">IP address</th>
            <th scope="col">Status</th>
          </tr>
        </thead>
        <tbody>
          {rows.devices.map((d) => (
            <tr key={d.device_id}>
              <td>{d.device_id}</td>
              <td>{d.name}</td>
              <td>{d.device_type}</td>
              <td>{d.ip_address}</td>
              <td>
                <span className={`badge ${d.status}`}>{d.status}</span>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export default App
