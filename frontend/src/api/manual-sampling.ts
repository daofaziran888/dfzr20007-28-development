import { request } from './client'

/** 人工采样工作流的接口封装：空态、委托、收样、正式来源、复核与回执交接。 */

export type StationAvailability = {
  河段: string
  状态: '可用' | '设备掉线' | '无站点'
  空态: boolean
  可以登记人工采样: boolean
  空态原因: string
  覆盖站点: {
    id: number
    站点名称: string
    设备型号: string
    设备状态: string
    最近上报: string
    恢复时间: string
  }[]
  覆盖范围外在线设备: { id: number; 站点名称: string }[]
  覆盖范围外设备计入: boolean
}

export type Commission = {
  id: number
  状态: string
  委托编号: string
  河段: string
  时段: string
  登记时间: string
  开始时间: string
  现场人: string
  空态原因: string
  空态说明: string
  站点名称: string
  站点恢复时点: string
  送检时间: string
  备注说明: string
}

export type SourceConfirmation = {
  河段: string
  时段: string
  待确认来源: boolean
  合格结果数: number
  正式来源: { 来源: string; 结果编号?: string } | null
  可以确认来源: boolean
  候选来源: { 结果id: number; 来源: string; 采用: string }[]
}

export type Trace = {
  河段: string
  时段: string
  人工委托: {
    id: number | null
    委托编号: string
    状态: string
    登记时间: string
    开始时间: string
    现场人: string
    空态原因: string
    送检时间: string
  }
  站点恢复时点: string
  站点: { id: number; 站点名称: string; 设备状态: string; 掉线时间: string; 恢复时间: string }[]
  样本结果: {
    结果id: number
    来源: string
    采样时间: string
    送达时间: string
    pH值: string
    溶解氧: string
    氨氮浓度: string
    采用: string
    瓶号: string
    瓶类型: string
  }[]
  正式来源: { 结果id: number; 来源: string; 采用: string } | null
  复核任务: {
    复核编号: string
    沿人工委托出船: boolean
    备用瓶保管人: string
    备用瓶去向: string
    接手人: string
    状态: string
  }
  事件: { id: number; 类型: string; 时刻: string; 说明: string; 操作人: string }[]
}

async function json<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await request(path, init)
  const payload = (await response.json()) as T & { ok?: boolean; message?: string }
  if (!response.ok || payload.ok === false) {
    throw new Error(payload.message ?? `接口返回 ${response.status}`)
  }
  return payload
}

const BASE = '/api/biz/manual-sampling'

function query(params: Record<string, string | undefined>): string {
  const search = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value) search.set(key, value)
  }
  const text = search.toString()
  return text ? `?${text}` : ''
}

export function stationAvailability(segment: string): Promise<StationAvailability> {
  return json(`${BASE}/station-availability${query({ segment })}`)
}

export function listCommissions(segment: string, period: string): Promise<{ items: Commission[] }> {
  return json(`${BASE}/commissions${query({ segment, period })}`)
}

export function registerCommission(values: {
  segment: string
  period: string
  site_person: string
  note?: string
}): Promise<{ commission: Commission }> {
  return json(`${BASE}/commissions`, { method: 'POST', body: JSON.stringify(values) })
}

export function acceptCommission(
  id: number,
  sitePerson?: string,
): Promise<{ commission: Commission }> {
  return json(`${BASE}/commissions/${id}/accept`, {
    method: 'POST',
    body: JSON.stringify({ site_person: sitePerson }),
  })
}

export function consumeCommission(id: number): Promise<{ source_confirmation: SourceConfirmation }> {
  return json(`${BASE}/commissions/${id}/consume`, { method: 'POST', body: '{}' })
}

export function adoptResult(resultId: number): Promise<{ references: unknown[] }> {
  return json(`${BASE}/results/${resultId}/adopt`, { method: 'POST', body: '{}' })
}

export function trace(segment: string, period: string): Promise<Trace> {
  return json(`${BASE}/trace${query({ segment, period })}`)
}
