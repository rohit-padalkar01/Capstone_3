export type DeviceType = 'router' | 'switch' | 'server'
export type DeviceStatus = 'online' | 'offline'

export interface Device {
  device_id: string
  name: string
  device_type: DeviceType
  ip_address: string
  status: DeviceStatus
}

export interface DeviceTotals {
  total: number
  online: number
  offline: number
}

export interface DeviceTypeStatusCount {
  device_type: DeviceType
  status: DeviceStatus
  count: number
}

export interface DeviceAlertCount {
  device_id: string
  name: string
  alert_count: number
}

export interface AttentionDevice extends DeviceAlertCount {
  status: DeviceStatus
}

export interface LatestDeviceAlert {
  device_id: string
  device_name: string
  message: string
  timestamp: string
}

export interface DeviceAnalytics {
  devices: DeviceTotals
  by_type_and_status: DeviceTypeStatusCount[]
  total_alerts: number
  alert_counts_per_device: DeviceAlertCount[]
  repeated_alert_devices: DeviceAlertCount[]
  attention_devices: AttentionDevice[]
  latest_alerts: LatestDeviceAlert[]
}
