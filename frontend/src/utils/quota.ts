import type { AgentMuseQuotaOut } from '@/types/muse'

export interface QuotaLevel {
  text: string
  badge: string
  bar: string
}

export function quotaPercent(quota: AgentMuseQuotaOut | null | undefined): number | null {
  const used = quota?.percent_used
  return typeof used === 'number' ? used : null
}

export function remainingPercent(quota: AgentMuseQuotaOut | null | undefined): number | null {
  const used = quotaPercent(quota)
  return used === null ? null : Math.max(0, Math.round((100 - used) * 10) / 10)
}

export function quotaLevel(percent: number | null): QuotaLevel {
  if (percent === null) return { text: '未知', badge: 'bg-[#F2F3F5] text-[#646A73]', bar: 'bg-[#C9CDD4]' }
  if (percent >= 90) return { text: '告急', badge: 'bg-[#FEECEB] text-[#CF1322]', bar: 'bg-[#F54A45]' }
  if (percent >= 70) return { text: '偏高', badge: 'bg-[#FFF0DB] text-[#D46B08]', bar: 'bg-[#FF8800]' }
  return { text: '充足', badge: 'bg-[#E8F8E5] text-[#237804]', bar: 'bg-[#00B96B]' }
}

export function formatTokenAmount(value: number | null | undefined): string {
  if (typeof value !== 'number') return '—'
  if (value >= 100_000_000) return `${Number((value / 100_000_000).toFixed(2))} 亿`
  if (value >= 10_000) return `${Number((value / 10_000).toFixed(1))} 万`
  return value.toLocaleString('zh-CN')
}

export function formatResetDate(timestamp: number | null | undefined): string {
  if (typeof timestamp !== 'number') return '—'
  const date = new Date(timestamp * 1000)
  return `${date.getMonth() + 1}月${date.getDate()}日`
}

export function formatResetCountdown(timestamp: number | null | undefined): string {
  if (typeof timestamp !== 'number') return ''
  const diff = timestamp * 1000 - Date.now()
  if (diff <= 0) return '即将重置'
  const days = Math.floor(diff / 86_400_000)
  const hours = Math.floor((diff % 86_400_000) / 3_600_000)
  const minutes = Math.floor((diff % 3_600_000) / 60_000)
  if (days > 0) return `${days} 天 ${hours} 小时后重置`
  if (hours > 0) return `${hours} 小时 ${minutes} 分后重置`
  return `${minutes} 分钟后重置`
}

export function quotaStatusLabel(status: string | null | undefined): string {
  const labels: Record<string, string> = { SUFFICIENT: '充足', EXHAUSTED: '已用尽', LIMITED: '受限', METERED: '按量计费' }
  return status ? labels[status] || status : '—'
}
