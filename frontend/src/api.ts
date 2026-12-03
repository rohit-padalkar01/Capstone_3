import type { Device, DeviceAnalytics, DeviceStatus, DeviceType } from './types'

export interface DeviceFilters {
  search?: string
  status?: DeviceStatus | ''
  device_type?: DeviceType | ''
}

export async function fetchDevices(
  filters: DeviceFilters = {},
  signal?: AbortSignal,
): Promise<Device[]> {
  const params = new URLSearchParams()
  const search = filters.search?.trim()
  if (search) params.set('search', search)
  if (filters.status) params.set('status', filters.status)
  if (filters.device_type) params.set('device_type', filters.device_type)
  const query = params.toString()
  const response = await fetch(query ? `/devices?${query}` : '/devices', {
    headers: { Accept: 'application/json' },
    signal,
  })
  if (!response.ok) {
    throw new Error(`Request failed with status ${response.status}`)
  }
  const data: unknown = await response.json()
  if (!Array.isArray(data)) {
    throw new Error('Unexpected response from the server')
  }
  return data as Device[]
}

export type NewDevice = Pick<Device, 'device_id' | 'name' | 'device_type' | 'ip_address' | 'status'>

export class ApiError extends Error {
  readonly status: number

  constructor(message: string, status: number) {
    super(message)
    this.status = status
  }
}

interface ValidationDetail {
  loc?: (string | number)[]
  msg?: string
}

function describeError(status: number, body: unknown): string {
  const detail = (body as { detail?: unknown } | null)?.detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    return (detail as ValidationDetail[])
      .map((d) => `${d.loc?.slice(1).join('.') ?? 'input'}: ${d.msg ?? 'invalid value'}`)
      .join('; ')
  }
  if (status >= 500) {
    return `Server error (${status}): the backend may be unavailable. Please try again.`
  }
  return `Request failed with status ${status}`
}

export async function createDevice(device: NewDevice): Promise<Device> {
  let response: Response
  try {
    response = await fetch('/devices', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
      body: JSON.stringify(device),
    })
  } catch {
    throw new ApiError('Network error: could not reach the server. Please try again.', 0)
  }
  const body: unknown = await response.json().catch(() => null)
  if (!response.ok) {
    throw new ApiError(describeError(response.status, body), response.status)
  }
  return body as Device
}

export async function fetchDeviceAnalytics(signal?: AbortSignal): Promise<DeviceAnalytics> {
  const response = await fetch('/analytics/devices', {
    headers: { Accept: 'application/json' },
    signal,
  })
  if (!response.ok) {
    throw new Error(`Request failed with status ${response.status}`)
  }
  const data = (await response.json()) as Partial<DeviceAnalytics> | null
  if (
    !data ||
    !Array.isArray(data.by_type_and_status) ||
    !Array.isArray(data.repeated_alert_devices) ||
    !Array.isArray(data.latest_alerts) ||
    typeof data.total_alerts !== 'number'
  ) {
    throw new Error('Unexpected response from the server')
  }
  return data as DeviceAnalytics
}
