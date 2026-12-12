import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { agentApi, channelApi, interactionApi, taskApi } from '@/api/endpoints'
import { useWsStore, type WsChannelEvent } from '@/stores/ws'
import type {
  AgentOut,
  ChannelOut,
  ContextBundleOut,
  InteractionOut,
  MessageOut,
  MuseNativeTaskOut,
  TaskOut,
} from '@/types/muse'

export interface ToastItem {
  id: number
  text: string
  tone: 'info' | 'success' | 'error'
}

export const useWorkspaceStore = defineStore('workspace', () => {
  const channels = ref<ChannelOut[]>([])
  const agents = ref<AgentOut[]>([])
  const activeChannelId = ref<number | null>(null)
  const messages = ref<MessageOut[]>([])
  const hasMoreMessages = ref(false)
  const loadingOlderMessages = ref(false)
  const tasks = ref<TaskOut[]>([])
  const museNativeTasks = ref<MuseNativeTaskOut[]>([])
  const museNativeLoading = ref(false)
  const interactions = ref<InteractionOut[]>([])
  const contextBundle = ref<ContextBundleOut | null>(null)
  const unreadByChannel = ref<Record<number, number>>({})
  const lastPreviewByChannel = ref<Record<number, string>>({})
  const toasts = ref<ToastItem[]>([])
  const latestHandshakedAgentId = ref<number | null>(null)
  let toastSeq = 0
  let unsubWs: (() => void) | null = null
  let unsubReconnect: (() => void) | null = null

  function notifyDesktop(title: string, body: string) {
    if (typeof window === 'undefined' || !('Notification' in window)) return
    if (document.visibilityState === 'visible') return
    if (Notification.permission === 'granted') {
      new Notification(title, { body: body.slice(0, 140) })
    }
  }

  const activeChannel = computed(() => channels.value.find((c) => c.id === activeChannelId.value) || null)
  const pendingInteractions = computed(() => interactions.value.filter((i) => i.status === 'pending'))
  const totalUnread = computed(() => Object.values(unreadByChannel.value).reduce((a, b) => a + b, 0))
  const onlineAgentCount = computed(
    () => agents.value.filter((a) => !['offline', 'pending_handshake', 'auth_expired'].includes(a.status)).length,
  )

  function pushToast(text: string, tone: ToastItem['tone'] = 'info') {
    const id = ++toastSeq
    toasts.value.push({ id, text, tone })
    window.setTimeout(() => {
      toasts.value = toasts.value.filter((t) => t.id !== id)
    }, 3200)
  }

  async function refreshAll() {
    const [chRes, agRes, interRes] = await Promise.all([
      channelApi.list(1, 100),
      agentApi.list(1, 100),
      interactionApi.list(undefined, undefined, 1, 100),
    ])
    channels.value = chRes.items
    agents.value = agRes.items
    interactions.value = interRes.items
    useWsStore().syncSubscriptions(channels.value.map((c) => c.id))
    if (!activeChannelId.value && channels.value.length > 0) {
      const general = channels.value.find((c) => c.slug === 'general') || channels.value[0]
      await selectChannel(general.id)
    } else if (activeChannelId.value) {
      await loadActiveChannelData(activeChannelId.value)
    }
  }

  async function loadMuseNativeTasks(channelId?: number) {
    const cid = channelId ?? activeChannelId.value ?? undefined
    museNativeLoading.value = true
    try {
      const res = await taskApi.listMuseNative(cid)
      if (!cid || cid === activeChannelId.value) museNativeTasks.value = res.items
    } catch {
      // ignore transient Meta sync errors
    } finally {
      museNativeLoading.value = false
    }
  }

  async function loadActiveChannelData(channelId: number) {
    const [msgRes, taskRes, ctxRes, interRes] = await Promise.all([
      channelApi.listMessages(channelId, 1, 100),
      taskApi.list(channelId, 1, 50),
      channelApi.getContext(channelId),
      interactionApi.list(undefined, undefined, 1, 100),
    ])
    messages.value = msgRes.items
    hasMoreMessages.value = Boolean(msgRes.has_more)
    tasks.value = taskRes.items
    contextBundle.value = ctxRes
    interactions.value = interRes.items
    const last = msgRes.items[msgRes.items.length - 1]
    if (last) lastPreviewByChannel.value[channelId] = `${last.sender_name}: ${last.content}`
    loadMuseNativeTasks(channelId)
  }

  async function loadOlderMessages(): Promise<number> {
    if (!activeChannelId.value || !hasMoreMessages.value || loadingOlderMessages.value) return 0
    const oldestId = messages.value[0]?.id
    if (!oldestId) return 0
    loadingOlderMessages.value = true
    try {
      const res = await channelApi.listMessages(activeChannelId.value, 1, 50, undefined, oldestId)
      const existing = new Set(messages.value.map((m) => m.id))
      const older = res.items.filter((m) => !existing.has(m.id))
      if (older.length) messages.value = [...older, ...messages.value]
      hasMoreMessages.value = Boolean(res.has_more)
      return older.length
    } finally {
      loadingOlderMessages.value = false
    }
  }

  async function selectChannel(channelId: number) {
    activeChannelId.value = channelId
    unreadByChannel.value[channelId] = 0
    useWsStore().subscribe(channelId)
    await loadActiveChannelData(channelId)
  }

  async function openDmWithAgent(agentId: number) {
    const ch = await channelApi.getOrCreateDm(agentId)
    const idx = channels.value.findIndex((c) => c.id === ch.id)
    if (idx === -1) channels.value.unshift(ch)
    else channels.value[idx] = ch
    await selectChannel(ch.id)
  }

  function handleWsEvent(ev: WsChannelEvent) {
    const { channel_id: chId, kind, payload } = ev
    if (kind === 'message.created') {
      const msg = payload as unknown as MessageOut
      lastPreviewByChannel.value[chId] = `${msg.sender_name}: ${msg.content}`
      if (chId === activeChannelId.value) {
        if (!messages.value.some((m) => m.id === msg.id)) messages.value.push(msg)
      } else {
        unreadByChannel.value[chId] = (unreadByChannel.value[chId] || 0) + 1
      }
      if (msg.msg_type === 'approval') {
        interactionApi.list(undefined, undefined, 1, 100).then((r) => (interactions.value = r.items)).catch(() => {})
        notifyDesktop(`Muse Hub · 等待审批 (@${msg.sender_name})`, msg.content)
      } else if (msg.sender_type === 'agent' && msg.meta?.proactive_push) {
        notifyDesktop(`Muse 提醒 · @${msg.sender_name}`, msg.content)
      }
      return
    }
    if (kind === 'message.updated') {
      const msg = payload as unknown as MessageOut
      const idx = messages.value.findIndex((m) => m.id === msg.id)
      if (idx !== -1) messages.value[idx] = msg
      return
    }
    if (kind === 'message.deleted') {
      const delId = Number(payload.id || payload.message_id)
      messages.value = messages.value.filter((m) => m.id !== delId)
      return
    }
    if (kind === 'channel.cleared' && chId === activeChannelId.value) {
      messages.value = []
      return
    }
    if (kind === 'agent.handshaked') {
      const id = Number(payload.id || payload.agent_id)
      latestHandshakedAgentId.value = id
      pushToast(`交手成功：@${String(payload.handle || '')} 已上线报到`, 'success')
      agentApi.list(1, 100).then((r) => (agents.value = r.items)).catch(() => {})
      channelApi.list(1, 100).then((r) => (channels.value = r.items)).catch(() => {})
      return
    }
    if (kind === 'agent.status') {
      const id = Number(payload.agent_id || payload.id)
      const target = agents.value.find((a) => a.id === id)
      if (target) {
        if (payload.status) target.status = String(payload.status) as AgentOut['status']
        if ('current_step' in payload) target.current_step = (payload.current_step as string | null) ?? null
        if (typeof payload.progress === 'number') target.progress = payload.progress
        if ('current_task_id' in payload) target.current_task_id = (payload.current_task_id as number | null) ?? null
      }
      return
    }
    if (kind === 'task.updated' && chId === activeChannelId.value) {
      taskApi.list(chId, 1, 50).then((r) => (tasks.value = r.items)).catch(() => {})
      return
    }
    if (kind === 'muse.tasks.updated' && chId === activeChannelId.value) {
      loadMuseNativeTasks(chId)
      return
    }
    if (kind === 'channel.muted') {
      const ch = channels.value.find((c) => c.id === chId)
      if (ch) ch.is_muted = Boolean(payload.is_muted)
      return
    }
    if (kind === 'interaction.resolved') {
      interactionApi.list(undefined, undefined, 1, 100).then((r) => (interactions.value = r.items)).catch(() => {})
      agentApi.list(1, 100).then((r) => (agents.value = r.items)).catch(() => {})
    }
  }

  async function syncMissedOnReconnect() {
    if (!activeChannelId.value) return
    const lastId = messages.value[messages.value.length - 1]?.id
    try {
      const res = await channelApi.listMessages(activeChannelId.value, 1, 100, lastId)
      for (const m of res.items) {
        if (!messages.value.some((existing) => existing.id === m.id)) messages.value.push(m)
      }
      const inter = await interactionApi.list(undefined, undefined, 1, 100)
      interactions.value = inter.items
    } catch {
      // ignore reconnect sync error
    }
  }

  function bindRealtime(token: string) {
    const ws = useWsStore()
    if (unsubWs) unsubWs()
    if (unsubReconnect) unsubReconnect()
    unsubWs = ws.onEvent(handleWsEvent)
    unsubReconnect = ws.onReconnect(() => syncMissedOnReconnect())
    ws.connect(token)
    if (typeof window !== 'undefined' && 'Notification' in window && Notification.permission === 'default') {
      Notification.requestPermission().catch(() => {})
    }
  }

  function teardownRealtime() {
    if (unsubWs) {
      unsubWs()
      unsubWs = null
    }
    if (unsubReconnect) {
      unsubReconnect()
      unsubReconnect = null
    }
    useWsStore().disconnect(true)
  }

  return {
    channels, agents, activeChannelId, activeChannel, messages, hasMoreMessages, loadingOlderMessages,
    tasks, museNativeTasks, museNativeLoading, interactions, contextBundle, unreadByChannel, lastPreviewByChannel,
    toasts, latestHandshakedAgentId, pendingInteractions, totalUnread, onlineAgentCount, pushToast, refreshAll,
    loadActiveChannelData, loadOlderMessages, loadMuseNativeTasks, selectChannel, openDmWithAgent, bindRealtime,
    teardownRealtime,
  }
})
