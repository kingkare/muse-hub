<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { Ban, Copy, Plus, RefreshCw, Ticket } from 'lucide-vue-next'
import { inviteCodeApi } from '@/api/invite-codes'
import { ApiError } from '@/api/client'
import type { InviteCodeOut } from '@/types/invite'

const emit = defineEmits<{ (e: 'toast', payload: { text: string; tone: 'info' | 'success' | 'error' }): void }>()

const STATUS_META: Record<InviteCodeOut['status'], { label: string; cls: string }> = {
  active: { label: '可用', cls: 'bg-[#E8F8E5] text-[#237804] border-[#B7EB8F]' },
  used: { label: '已用完', cls: 'bg-[#F2F3F5] text-[#646A73] border-[#DEE0E3]' },
  expired: { label: '已过期', cls: 'bg-[#FFF7E6] text-[#AD4E00] border-[#FFD591]' },
  disabled: { label: '已停用', cls: 'bg-[#FEECEB] text-[#CF1322] border-[#FECACA]' },
}

const rows = ref<InviteCodeOut[]>([])
const total = ref(0)
const loading = ref(false)
const creating = ref(false)
const busyId = ref<number | null>(null)
const errorMsg = ref('')
const createdCode = ref('')
const maxUses = ref(1)
const expiresDays = ref<number | null>(7)
const note = ref('')

function formatDate(value: string | null): string {
  if (!value) return '不限'
  return new Date(value).toLocaleString('zh-CN', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  })
}

async function load() {
  loading.value = true
  errorMsg.value = ''
  try {
    const page = await inviteCodeApi.list(1, 50)
    rows.value = page.items
    total.value = page.total
  } catch (err) {
    errorMsg.value = err instanceof ApiError ? err.message : '读取邀请码失败'
  } finally {
    loading.value = false
  }
}

async function create() {
  const uses = Number(maxUses.value)
  if (!Number.isInteger(uses) || uses < 1 || uses > 100) {
    errorMsg.value = '可注册次数需为 1-100 的整数'
    return
  }
  const rawDays = expiresDays.value
  const days = rawDays === null || rawDays === undefined || String(rawDays).trim() === '' ? null : Number(rawDays)
  if (days !== null && (!Number.isInteger(days) || days < 1 || days > 365)) {
    errorMsg.value = '有效期需为 1-365 天，留空表示不限'
    return
  }
  creating.value = true
  errorMsg.value = ''
  createdCode.value = ''
  try {
    const row = await inviteCodeApi.create({
      max_uses: uses,
      expires_in_days: days,
      note: note.value.trim(),
    })
    createdCode.value = row.code
    note.value = ''
    emit('toast', { text: '邀请码已生成，复制后发送给新成员', tone: 'success' })
    await load()
  } catch (err) {
    errorMsg.value = err instanceof ApiError ? err.message : '生成邀请码失败'
  } finally {
    creating.value = false
  }
}

async function toggleDisabled(row: InviteCodeOut) {
  busyId.value = row.id
  try {
    const updated = await inviteCodeApi.update(row.id, { disabled: !row.disabled })
    rows.value = rows.value.map((item) => (item.id === updated.id ? updated : item))
    emit('toast', { text: updated.disabled ? '邀请码已停用' : '邀请码已重新启用', tone: 'success' })
  } catch (err) {
    emit('toast', { text: err instanceof ApiError ? err.message : '更新邀请码失败', tone: 'error' })
  } finally {
    busyId.value = null
  }
}

function copyCode(code: string) {
  navigator.clipboard?.writeText(code)
    .then(() => emit('toast', { text: '邀请码已复制', tone: 'success' }))
    .catch(() => emit('toast', { text: '复制失败，请手动选择', tone: 'error' }))
}

onMounted(load)
</script>

<template>
  <section class="p-4 rounded-xl border border-[#E4E7EE] bg-[#FAFAFB] space-y-3">
    <div class="flex items-center justify-between gap-2">
      <div class="flex items-center gap-1.5 font-semibold text-[13px] text-[#1F2329]">
        <Ticket class="w-4 h-4 text-[#00B96B]" />邀请码管理
        <span class="text-[11px] text-[#8F959E] font-normal">共 {{ total }} 个</span>
      </div>
      <button :disabled="loading" class="p-1 rounded hover:bg-white text-[#8F959E]" title="刷新" @click="load">
        <RefreshCw class="w-3.5 h-3.5" :class="{ 'animate-spin': loading }" />
      </button>
    </div>
    <p class="text-[11px] text-[#646A73]">邀请码注册后直接创建管理员账号。默认仅展示最近 50 个，可随时停用。</p>

    <div class="grid grid-cols-2 sm:grid-cols-[72px_92px_1fr_auto] gap-2 items-center">
      <label class="text-[11px] text-[#646A73]">可用次数
        <input v-model.number="maxUses" type="number" min="1" max="100" class="mt-1 w-full px-2 py-1.5 rounded-md border border-[#DEE0E3] bg-white" />
      </label>
      <label class="text-[11px] text-[#646A73]">有效天数
        <input v-model.number="expiresDays" type="number" min="1" max="365" placeholder="不限" class="mt-1 w-full px-2 py-1.5 rounded-md border border-[#DEE0E3] bg-white" />
      </label>
      <label class="text-[11px] text-[#646A73]">备注
        <input v-model="note" type="text" maxlength="120" placeholder="例如：给运营同事" class="mt-1 w-full px-2 py-1.5 rounded-md border border-[#DEE0E3] bg-white" />
      </label>
      <button :disabled="creating" class="mt-5 h-[30px] px-3 rounded-md bg-[#00B96B] hover:bg-[#009A58] disabled:opacity-50 text-white font-medium inline-flex items-center gap-1 justify-center" @click="create">
        <Plus class="w-3.5 h-3.5" />{{ creating ? '生成中...' : '生成' }}
      </button>
    </div>

    <div v-if="createdCode" class="flex items-center gap-2 p-2.5 rounded-lg bg-[#E8F8E5] border border-[#B7EB8F]">
      <span class="text-[11px] text-[#237804] shrink-0">新邀请码：</span>
      <code class="flex-1 font-mono text-[13px] tracking-wider text-[#1F2329]">{{ createdCode }}</code>
      <button class="px-2 py-1 rounded bg-[#00B96B] text-white inline-flex items-center gap-1 text-[11px]" @click="copyCode(createdCode)">
        <Copy class="w-3 h-3" />复制
      </button>
    </div>

    <p v-if="errorMsg" class="text-[11px] text-[#CF1322] bg-[#FEECEB] px-2.5 py-1.5 rounded">{{ errorMsg }}</p>

    <div v-if="rows.length" class="space-y-1.5">
      <div v-for="row in rows" :key="row.id" class="flex flex-wrap items-center gap-2 px-2.5 py-2 rounded-lg bg-white border border-[#EBEDF0]">
        <code class="font-mono text-[12px] tracking-wider text-[#1F2329]">{{ row.code }}</code>
        <span class="px-1.5 py-0.5 rounded border text-[10px]" :class="STATUS_META[row.status].cls">{{ STATUS_META[row.status].label }}</span>
        <span class="text-[11px] text-[#646A73]">{{ row.used_count }}/{{ row.max_uses }} 次</span>
        <span class="text-[11px] text-[#8F959E]">到期 {{ formatDate(row.expires_at) }}</span>
        <span v-if="row.note" class="text-[11px] text-[#646A73] truncate max-w-[140px]" :title="row.note">{{ row.note }}</span>
        <span class="flex-1" />
        <button class="p-1 rounded hover:bg-[#F2F3F5] text-[#8F959E]" title="复制邀请码" @click="copyCode(row.code)">
          <Copy class="w-3.5 h-3.5" />
        </button>
        <button
          v-if="!row.disabled"
          :disabled="busyId === row.id"
          class="px-2 py-1 rounded border border-[#FECACA] text-[#CF1322] hover:bg-[#FEECEB] disabled:opacity-50 inline-flex items-center gap-1 text-[11px]"
          @click="toggleDisabled(row)"
        >
          <Ban class="w-3 h-3" />停用
        </button>
        <button
          v-else
          :disabled="busyId === row.id"
          class="px-2 py-1 rounded border border-[#B7EB8F] text-[#237804] hover:bg-[#E8F8E5] disabled:opacity-50 text-[11px]"
          @click="toggleDisabled(row)"
        >启用</button>
      </div>
    </div>
    <p v-else-if="!loading" class="text-[11px] text-[#8F959E] text-center py-2">还没有邀请码，先生成一个吧。</p>
  </section>
</template>
