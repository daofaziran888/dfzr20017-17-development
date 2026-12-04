/** 巡演签派清册专用接口封装：导入预览/入库、场次分组、送签、办结、更正与领用。 */
import { request, fetchJson } from './client'
import type { EntryRow } from '@/data/types'

export type TourRow = EntryRow & {
  来源文件?: string
  文件行号?: number
  场次编号?: string
  巡演名称?: string
  举办时间?: string
  时间原文?: string
  时间合法?: boolean
  符合合作范围?: boolean
  举办场地?: string
  合作方?: string
  接收方?: string
  行程类型?: string
  改期行?: boolean
  搭建情况?: string
  搭建已开始?: boolean
  出处?: string
  重复场次?: boolean
  承接结论?: string
  未签原因?: string
  搭建指引?: string
  搭建安排?: string
  继续原场地搭建?: boolean | null
  运输安排?: string
  签派日期?: string
  领用状态?: string
  领用协议ID?: number | null
  领用协议编号?: string
  登记编号?: string
  导入结果?: string
  保留原时间?: string
  保留接收方?: string
  时间错误?: string
  重复场次提示?: string
}

export type InvalidLine = { 文件行号: number; 举办时间: string; 时间错误: string }

export type ImportResult = {
  ok: boolean
  message: string
  file_name: string
  persisted?: boolean
  total: number
  valid_count: number
  invalid_count: number
  duplicate_count: number
  duplicate_lines?: number[]
  invalid_lines: InvalidLine[]
  lines: TourRow[]
  created?: number
  recognized?: number
  updated?: number
  protected?: number
  corrected?: number
  items?: TourRow[]
}

export type SessionGroup = {
  session_key: string
  场次编号: string
  巡演名称: string
  rows: TourRow[]
  row_count: number
  resolved_id: number | null
  resolution: 'original' | 'rescheduled' | 'pending' | string
  办结状态: string
  continue_original_setup: boolean | null
  是否继续原场地搭建: boolean | null
  搭建决定: string
  unsigned_rows: { id: number; 文件行号: number; 出处: string; 未签原因: string }[]
}

export type ActionEnvelope = {
  ok: boolean
  message: string
  entry?: TourRow | null
  session_groups?: SessionGroup[]
}

export type ImportRequestBody = {
  file_name?: string
  content?: string
  rows?: Record<string, unknown>[]
  contract_start?: string
  contract_end?: string
}

async function postJson<T>(path: string, body: unknown): Promise<T> {
  const response = await request(path, {
    method: 'POST',
    body: JSON.stringify(body ?? {}),
  })
  const data = (await response.json().catch(() => ({}))) as T & { message?: string }
  if (!response.ok) {
    throw new Error(data.message || `接口返回 ${response.status}，操作未完成`)
  }
  return data
}

export function previewTourImport(body: ImportRequestBody): Promise<ImportResult> {
  return postJson<ImportResult>('/api/tour_dispatch/import/preview', body)
}

export function commitTourImport(body: ImportRequestBody): Promise<ImportResult> {
  return postJson<ImportResult>('/api/tour_dispatch/import', body)
}

export function listSessionGroups(): Promise<{ ok: boolean; total: number; groups: SessionGroup[] }> {
  return fetchJson('/api/tour_dispatch/session-groups')
}

export function listValidSessions(): Promise<{ ok: boolean; total: number; items: TourRow[] }> {
  return fetchJson('/api/tour_dispatch/valid-sessions')
}

export function dispatchTourRow(id: number, receiver?: string): Promise<ActionEnvelope> {
  return postJson<ActionEnvelope>(`/api/tour_dispatch/${id}/dispatch`, { receiver: receiver ?? null })
}

export function acceptTourRow(
  id: number,
  resolution: 'original' | 'rescheduled',
  remark?: string,
): Promise<ActionEnvelope> {
  return postJson<ActionEnvelope>(`/api/tour_dispatch/${id}/accept`, { resolution, remark })
}

export function correctTourTime(id: number, time: string): Promise<ActionEnvelope> {
  return postJson<ActionEnvelope>(`/api/tour_dispatch/${id}/correct-time`, { time })
}

export function requisitionCooperation(coopId: number, ref: number | string): Promise<ActionEnvelope> {
  return postJson<ActionEnvelope>(`/api/cooperation/${coopId}/requisition`, { tour_dispatch_id: ref })
}
