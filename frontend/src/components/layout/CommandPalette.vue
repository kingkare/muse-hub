<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, watch, type Component } from 'vue'
import { ArrowDown, ArrowUp, Bot, CornerDownLeft, Hash, ListTodo, Plus, Search, Settings, ShieldCheck, Sparkles, TerminalSquare, X } from 'lucide-vue-next'
import type { AgentOut, ChannelOut, TaskOut } from '@/types/muse'

type NavTarget = 'chat' | 'agents' | 'roles' | 'approvals'
type IconKey = 'task' | 'channel' | 'agent' | 'board' | 'vm' | 'settings' | 'roles' | 'approvals' | 'add'
type PaletteItem = { id: string; group: string; label: string; hint: string; icon: IconKey; keywords?: string; run: () => void }

const props = defineProps<{
  open: boolean
  channels: ChannelOut[]
  agents: AgentOut[]
  tasks: TaskOut[]
  activeChannelId: number | null
}>()

const emit = defineEmits<{
  close: []
  requestOpen: []
  selectChannel: [channelId: number]
  openDm: [agentId: number]
  openTask: [taskId: number]
  createTask: []
  createChannel: []
  addAgent: []
  openSettings: []
  openTasks: []
  openVm: []
  setNav: [section: NavTarget]
}>()

const icons: Record<IconKey, Component> = {
  task: ListTodo, channel: Hash, agent: Bot, board: ListTodo, vm: TerminalSquare,
  settings: Settings, roles: Sparkles, approvals: ShieldCheck, add: Plus,
}

const statusText: Record<TaskOut['status'], string> = {
  pending: '排队中', running: '进行中', waiting_human: '待审批', done: '已完成', failed: '已失败', cancelled: '已取消',
}

const query = ref('')
const activeIndex = ref(0)
const inputRef = ref<HTMLInputElement | null>(null)
const panelRef = ref<HTMLElement | null>(null)
const listRef = ref<HTMLElement | null>(null)

const actionItems = computed<PaletteItem[]>(() => {
  const active = props.channels.find((c) => c.id === props.activeChannelId)
  const items: PaletteItem[] = []
  if (active) {
    items.push({ id: 'create-task', group: '操作', label: '新建任务', hint: `在 #${active.name} 派发任务`, icon: 'task', keywords: 'new task', run: () => emit('createTask') })
  }
  items.push(
    { id: 'create-channel', group: '操作', label: '新建频道', hint: '创建群聊频道', icon: 'channel', keywords: 'new channel', run: () => emit('createChannel') },
    { id: 'add-agent', group: '操作', label: '添加 Muse 账号', hint: '接入新的 Muse 智能体', icon: 'add', keywords: 'agent muse', run: () => emit('addAgent') },
    { id: 'open-tasks', group: '导航', label: '打开任务看板', hint: '查看当前频道任务', icon: 'board', run: () => emit('openTasks') },
    { id: 'open-vm', group: '导航', label: '打开当前频道 VM', hint: '云端浏览器与工作区', icon: 'vm', run: () => emit('openVm') },
    { id: 'open-agents', group: '导航', label: '智能体目录', hint: 'Muse 军团', icon: 'agent', keywords: 'agents', run: () => emit('setNav', 'agents') },
    { id: 'open-roles', group: '导航', label: '角色卡模板库', hint: '一键赋予人设', icon: 'roles', run: () => emit('setNav', 'roles') },
    { id: 'open-approvals', group: '导航', label: '审批中心', hint: '待处理审批', icon: 'approvals', run: () => emit('setNav', 'approvals') },
    { id: 'open-settings', group: '导航', label: '系统设置', hint: '告警 Webhook 与偏好', icon: 'settings', run: () => emit('openSettings') },
  )
  return items
})

const channelItems = computed<PaletteItem[]>(() => props.channels.map((ch) => ({
  id: `channel-${ch.id}`, group: '频道', label: ch.name,
  hint: ch.channel_type === 'dm' ? '私聊' : `#${ch.slug}`,
  icon: ch.channel_type === 'dm' ? 'agent' : 'channel', keywords: `${ch.slug} ${ch.topic}`,
  run: () => emit('selectChannel', ch.id),
})))

const agentItems = computed<PaletteItem[]>(() => props.agents.map((a) => ({
  id: `agent-${a.id}`, group: '智能体', label: a.display_name || a.handle,
  hint: `@${a.handle} · ${a.status}`, icon: 'agent', keywords: `${a.role} ${a.capabilities.join(' ')}`,
  run: () => emit('openDm', a.id),
})))

const taskItems = computed<PaletteItem[]>(() => props.tasks.map((t) => ({
  id: `task-${t.id}`, group: '任务', label: t.title,
  hint: `#${t.id} · ${statusText[t.status] || t.status}`, icon: 'task', keywords: t.instruction,
  run: () => emit('openTask', t.id),
})))

const groups = computed(() => {
  const q = query.value.trim().toLowerCase()
  const all = [...actionItems.value, ...channelItems.value, ...agentItems.value, ...taskItems.value]
  const matched = q ? all.filter((i) => `${i.label} ${i.hint} ${i.keywords || ''}`.toLowerCase().includes(q)) : all
  const map = new Map<string, PaletteItem[]>()
  for (const item of matched) {
    const bucket = map.get(item.group) || []
    bucket.push(item)
    map.set(item.group, bucket)
  }
  return Array.from(map, ([name, items]) => ({ name, items }))
})

const flatItems = computed(() => groups.value.flatMap((g) => g.items))
const activeItem = computed(() => flatItems.value[activeIndex.value] || null)

function itemIndex(item: PaletteItem) { return flatItems.value.indexOf(item) }
function move(delta: number) {
  if (!flatItems.value.length) return
  activeIndex.value = (activeIndex.value + delta + flatItems.value.length) % flatItems.value.length
}
function runItem(item: PaletteItem) {
  emit('close')
  item.run()
}
function onSearchKeydown(e: KeyboardEvent) {
  if (e.key === 'ArrowDown') { e.preventDefault(); move(1) }
  else if (e.key === 'ArrowUp') { e.preventDefault(); move(-1) }
  else if (e.key === 'Enter') { e.preventDefault(); if (activeItem.value) runItem(activeItem.value) }
  else if (e.key === 'Escape') { e.preventDefault(); emit('close') }
}
function onGlobalKeydown(e: KeyboardEvent) {
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
    e.preventDefault()
    if (props.open) emit('close')
    else emit('requestOpen')
    return
  }
  if (e.key === 'Escape' && props.open) emit('close')
}
watch(query, () => { activeIndex.value = 0 })
watch(() => props.open, (open) => {
  if (!open) return
  query.value = ''
  activeIndex.value = 0
  nextTick(() => { inputRef.value?.focus(); listRef.value?.scrollTo({ top: 0 }) })
})
watch(activeIndex, () => nextTick(() => {
  panelRef.value?.querySelector<HTMLElement>('[data-active="true"]')?.scrollIntoView({ block: 'nearest' })
}))
onMounted(() => window.addEventListener('keydown', onGlobalKeydown))
onUnmounted(() => window.removeEventListener('keydown', onGlobalKeydown))
</script>

<template>
  <Teleport to="body">
    <div v-if="open" class="fixed inset-0 z-[90] bg-black/40 backdrop-blur-[2px] flex items-start justify-center px-4 pt-[10vh]" @mousedown.self="emit('close')">
      <div ref="panelRef" role="dialog" aria-modal="true" aria-label="全局命令面板" class="w-full max-w-[620px] rounded-2xl bg-white shadow-2xl border border-black/10 overflow-hidden">
        <div class="flex items-center gap-3 px-4 h-[52px] border-b border-[#EBEDF0]">
          <Search class="w-[18px] h-[18px] text-[#8F959E] shrink-0" />
          <input ref="inputRef" v-model="query" type="text" autocomplete="off" spellcheck="false" placeholder="搜索频道、智能体、任务，或输入命令…" class="flex-1 min-w-0 bg-transparent outline-none text-[14px] text-[#1F2329] placeholder:text-[#B0B6BF]" @keydown="onSearchKeydown" />
          <button class="p-1 rounded text-[#8F959E] hover:text-[#1F2329] hover:bg-[#F2F3F5]" title="关闭" @click="emit('close')"><X class="w-4 h-4" /></button>
        </div>
        <div ref="listRef" class="max-h-[52vh] overflow-y-auto feishu-scroll py-2">
          <div v-if="!flatItems.length" class="px-4 py-10 text-center text-xs text-[#8F959E]">没有匹配结果</div>
          <template v-for="group in groups" :key="group.name">
            <div class="px-4 pt-2 pb-1 text-[10px] font-semibold tracking-wider text-[#8F959E]">{{ group.name }}</div>
            <button
              v-for="item in group.items"
              :key="item.id"
              :data-active="itemIndex(item) === activeIndex"
              class="w-full px-3 py-2 flex items-center gap-3 text-left transition-colors"
              :class="itemIndex(item) === activeIndex ? 'bg-[#EBF2FF]' : 'hover:bg-[#F7F8FA]'"
              @mousemove="activeIndex = itemIndex(item)"
              @click="runItem(item)"
            >
              <span class="w-7 h-7 rounded-md flex items-center justify-center shrink-0" :class="itemIndex(item) === activeIndex ? 'bg-[#3370FF] text-white' : 'bg-[#F2F3F5] text-[#646A73]'">
                <component :is="icons[item.icon]" class="w-4 h-4" />
              </span>
              <span class="min-w-0 flex-1">
                <span class="block text-[13px] font-medium text-[#1F2329] truncate">{{ item.label }}</span>
                <span class="block text-[11px] text-[#8F959E] truncate">{{ item.hint }}</span>
              </span>
              <CornerDownLeft v-if="itemIndex(item) === activeIndex" class="w-3.5 h-3.5 text-[#3370FF] shrink-0" />
            </button>
          </template>
        </div>
        <div class="h-9 px-4 border-t border-[#EBEDF0] bg-[#FAFBFC] flex items-center justify-between text-[10px] text-[#8F959E]">
          <span class="flex items-center gap-1.5"><ArrowUp class="w-3 h-3" /><ArrowDown class="w-3 h-3" />选择 <CornerDownLeft class="w-3 h-3 ml-1" />执行</span>
          <span>Esc 关闭 · Ctrl K 唤起</span>
        </div>
      </div>
    </div>
  </Teleport>
</template>
