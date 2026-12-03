import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type { ActionResult, EntryRow, OverviewResult, PageResult } from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters)
  query.set('size', '200')
  const items: EntryRow[] = []
  for (let page = 1; ; page++) {
    query.set('page', String(page))
    const response = await request(`/api/${key}?${query}`)
    if (!response.ok) throw new Error('业务数据读取失败')
    const result: PageResult = await response.json()
    items.push(...result.items)
    if (!result.items.length || items.length >= result.total) {
      return { ...result, items, total: items.length }
    }
  }
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  const response = await request(`/api/${key}`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export async function runAction(
  key: string,
  id: number,
  action: string,
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action }),
  })
  return await response.json()
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}/export?${query}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  const response = await request('/api/overview')
  if (!response.ok) throw new Error('运营概览读取失败')
  return await response.json()
}

// ---- 跨模块增强 API ----

export async function fetchCrossChain(module: string, entryId: number): Promise<any> {
  const response = await request(`/api/cross/chain/${module}/${entryId}`)
  if (!response.ok) throw new Error('链路追溯失败')
  return await response.json()
}

export async function fetchCrossSummary(module: string, entryId?: number): Promise<any> {
  const query = entryId ? `?entry_id=${entryId}` : ''
  const response = await request(`/api/cross/summary/${module}${query}`)
  if (!response.ok) throw new Error('链路摘要失败')
  return await response.json()
}

export async function fetchBoreholeChain(boreholeId: string): Promise<any> {
  const response = await request(`/api/borehole/${boreholeId}/chain`)
  if (!response.ok) throw new Error('钻孔链路查询失败')
  return await response.json()
}

export async function fetchReportCompleteness(reportId: number): Promise<any> {
  const response = await request(`/api/report/${reportId}/completeness`)
  if (!response.ok) throw new Error('报告完备度查询失败')
  return await response.json()
}

export async function fetchEquipmentReadiness(): Promise<any> {
  const response = await request('/api/equipment/readiness')
  if (!response.ok) throw new Error('设备就绪查询失败')
  return await response.json()
}

export async function fetchQualityAudit(): Promise<any> {
  const response = await request('/api/quality/audit')
  if (!response.ok) throw new Error('质量审计失败')
  return await response.json()
}

// ---- 断链检索与补正回执 ----

export async function fetchBrokenLinks(level = '', page = 1, size = 100): Promise<any> {
  const query = new URLSearchParams()
  if (level) query.set('level', level)
  query.set('page', String(page))
  query.set('size', String(size))
  const response = await request(`/api/cross/broken-links?${query}`)
  if (!response.ok) throw new Error('断链检索失败')
  return await response.json()
}

export async function openRepair(payload: {
  module: string
  entry_id: number
  level: string
  受理岗位?: string
  办理人?: string
  说明?: string
  补正引用值?: string
}): Promise<any> {
  const response = await request('/api/cross/broken-links/repair', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
  return await response.json()
}

export async function fetchRepairs(status = '', 对象编号 = ''): Promise<any> {
  const query = new URLSearchParams()
  if (status) query.set('status', status)
  if (对象编号) query.set('对象编号', 对象编号)
  const response = await request(`/api/cross/repairs?${query}`)
  if (!response.ok) throw new Error('回执查询失败')
  return await response.json()
}

export async function fetchRepairDetail(receiptId: number): Promise<any> {
  const response = await request(`/api/cross/repairs/${receiptId}`)
  if (!response.ok) throw new Error('回执详情查询失败')
  return await response.json()
}

export async function addRepairMaterial(
  receiptId: number,
  payload: { 材料名称: string; 材料类型?: string; 项目编号: string; 提供人?: string },
): Promise<any> {
  const response = await request(`/api/cross/repairs/${receiptId}/materials`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
  return await response.json()
}

export async function transferRepair(
  receiptId: number,
  payload: { 目标岗位: string; 说明?: string },
): Promise<any> {
  const response = await request(`/api/cross/repairs/${receiptId}/transfer`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
  return await response.json()
}

export async function signRepair(
  receiptId: number,
  payload: { 签署人: string; 归属项目编号: string; 处理理由?: string },
): Promise<any> {
  const response = await request(`/api/cross/repairs/${receiptId}/sign`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
  return await response.json()
}

export async function confirmRepair(receiptId: number, 确认人 = ''): Promise<any> {
  const response = await request(`/api/cross/repairs/${receiptId}/confirm`, {
    method: 'POST',
    body: JSON.stringify({ 确认人 }),
  })
  return await response.json()
}

export async function fetchProjectBoreholes(projectId: number): Promise<any> {
  const response = await request(`/api/cross/project/${projectId}/boreholes`)
  if (!response.ok) throw new Error('项目钻孔清单查询失败')
  return await response.json()
}