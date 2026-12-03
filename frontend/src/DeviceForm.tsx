import { useState } from 'react'
import type { FormEvent } from 'react'
import { createDevice } from './api'
import type { Device, DeviceStatus, DeviceType } from './types'

const DEVICE_TYPES: DeviceType[] = ['router', 'switch', 'server']
const STATUSES: DeviceStatus[] = ['online', 'offline']
const IPV4 = /^(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)$/

interface Props {
  onCreated: (device: Device) => void
  onCancel: () => void
}

type Errors = Partial<Record<'device_id' | 'name' | 'ip_address', string>>

export default function DeviceForm({ onCreated, onCancel }: Props) {
  const [deviceId, setDeviceId] = useState('')
  const [name, setName] = useState('')
  const [deviceType, setDeviceType] = useState<DeviceType>('router')
  const [ipAddress, setIpAddress] = useState('')
  const [status, setStatus] = useState<DeviceStatus>('online')
  const [errors, setErrors] = useState<Errors>({})
  const [submitError, setSubmitError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)

  function validate(): Errors {
    const found: Errors = {}
    if (!deviceId.trim()) found.device_id = 'Device ID is required.'
    if (!name.trim()) found.name = 'Device name is required.'
    if (!ipAddress.trim()) found.ip_address = 'IP address is required.'
    else if (!IPV4.test(ipAddress.trim())) found.ip_address = 'Enter a valid IPv4 address, e.g. 192.168.1.10.'
    return found
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault()
    setSubmitError(null)
    const found = validate()
    setErrors(found)
    if (Object.keys(found).length > 0) return

    setSubmitting(true)
    try {
      const created = await createDevice({
        device_id: deviceId.trim(),
        name: name.trim(),
        device_type: deviceType,
        ip_address: ipAddress.trim(),
        status,
      })
      onCreated(created)
    } catch (error: unknown) {
      setSubmitError(error instanceof Error ? error.message : 'Unable to register device')
      setSubmitting(false)
    }
  }

  return (
    <form className="device-form" onSubmit={handleSubmit} noValidate aria-labelledby="device-form-title">
      <h2 id="device-form-title">Add device</h2>
      <div className="form-grid">
        <Field label="Device ID" id="device_id" error={errors.device_id}>
          <input id="device_id" value={deviceId} onChange={(e) => setDeviceId(e.target.value)}
            required aria-invalid={!!errors.device_id} aria-describedby={errors.device_id ? 'device_id-error' : undefined}
            autoComplete="off" />
        </Field>
        <Field label="Name" id="name" error={errors.name}>
          <input id="name" value={name} onChange={(e) => setName(e.target.value)}
            required aria-invalid={!!errors.name} aria-describedby={errors.name ? 'name-error' : undefined}
            autoComplete="off" />
        </Field>
        <Field label="Type" id="device_type">
          <select id="device_type" value={deviceType} onChange={(e) => setDeviceType(e.target.value as DeviceType)}>
            {DEVICE_TYPES.map((t) => <option key={t} value={t}>{t}</option>)}
          </select>
        </Field>
        <Field label="IP address" id="ip_address" error={errors.ip_address}>
          <input id="ip_address" value={ipAddress} onChange={(e) => setIpAddress(e.target.value)}
            required inputMode="decimal" placeholder="192.168.1.10"
            aria-invalid={!!errors.ip_address} aria-describedby={errors.ip_address ? 'ip_address-error' : undefined}
            autoComplete="off" />
        </Field>
        <Field label="Status" id="status">
          <select id="status" value={status} onChange={(e) => setStatus(e.target.value as DeviceStatus)}>
            {STATUSES.map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
        </Field>
      </div>
      {submitError && <p className="form-error" role="alert">{submitError}</p>}
      <div className="form-actions">
        <button type="submit" className="btn primary" disabled={submitting}>
          {submitting ? 'Registering…' : 'Register device'}
        </button>
        <button type="button" className="btn" onClick={onCancel} disabled={submitting}>Cancel</button>
      </div>
    </form>
  )
}

function Field({ label, id, error, children }: { label: string; id: string; error?: string; children: React.ReactNode }) {
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      {children}
      {error && <span id={`${id}-error`} className="field-error">{error}</span>}
    </div>
  )
}
