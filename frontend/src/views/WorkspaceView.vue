<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref } from 'vue'
import { useAuthStore } from '@/stores/auth'
import { useWsStore } from '@/stores/ws'
import { useWorkspaceStore } from '@/stores/workspace'
import { useWorkspaceActions } from '@/composables/useWorkspaceActions'
import { ApiError } from '@/api/client'
import AppNavRail, { type NavSection } from '@/components/layout/AppNavRail.vue'
import MobileBottomNav from '@/components/layout/MobileBottomNav.vue'
import SessionListPane from '@/components/layout/SessionListPane.vue'
import ChatStage from '@/components/chat/ChatStage.vue'
import RightDrawer from '@/components/layout/RightDrawer.vue'
import AgentDirectoryView from '@/components/agents/AgentDirectoryView.vue'
import RoleGalleryView from '@/components/roles/RoleGalleryView.vue'
import ApprovalCenterView from '@/components/tasks/ApprovalCenterView.vue'
import AddAgentModal from '@/components/agents/AddAgentModal.vue'
import CloudLoginModal from '@/components/vm/CloudLoginModal.vue'
import VmScreenModal from '@/components/vm/VmScreenModal.vue'
import WorkspaceFilesModal from '@/components/vm/WorkspaceFilesModal.vue'
import SettingsModal from '@/components/settings/SettingsModal.vue'
import CreateChannelModal from '@/components/channels/CreateChannelModal.vue'
import CreateTaskModal from '@/components/tasks/CreateTaskModal.vue'
import CommandPalette from '@/components/layout/CommandPalette.vue'
import SecretDispatchModal from '@/components/channels/SecretDispatchModal.vue'
import type { AgentOut } from '@/types/muse'

const auth = useAuthStore()
const ws = useWsStore()
const store = useWorkspaceStore()
const actions = useWorkspaceActions()

const activeNav = ref<NavSection>('chat')
const drawerOpen = ref(typeof window !== 'undefined' ? window.innerWidth >= 1024 : true)
const mobileNavOpen = ref(false)
const rightTab = ref<'tasks' | 'ctx' | 'files'>('tasks')
const chatStageRef = ref<InstanceType<typeof ChatStage> | null>(null)
const addAgentOpen = ref(false)
const editingAgent = ref<AgentOut | null>(null)
const cloudLoginAgent = ref<AgentOut | null>(null)
const cloudLoginMode = ref<'login' | 'browse'>('login')
const vmScreenAgent = ref<AgentOut | null>(null)

function openCloudBrowser(agent: AgentOut, mode: 'login' | 'browse') {
  vmScreenAgent.value = null
  cloudLoginMode.value = mode
  cloudLoginAgent.value = agent
}
const workspaceFilesAgent = ref<AgentOut | null>(null)
const settingsOpen = ref(false)
const directAgents = computed(() => store.agents.filter((a) => a.transport === 'muse_direct'))

function openActiveChannelVm() {
  const ch = store.activeChannel
  if (ch?.dm_agent_id) {
    const dm = directAgents.value.find((a) => a.id === ch.dm_agent_id)
    if (dm) { vmScreenAgent.value = dm; return }
  }
  const memberIds = new Set(ch?.members.map((m) => m.agent_id) || [])
  vmScreenAgent.value = directAgents.value.find((a) => memberIds.has(a.id)) || directAgents.value[0] || null
}
const channelModalOpen = ref(false)
const channelModalMode = ref<'create' | 'members'>('create')
const taskModalOpen = ref(false)
const secretModalOpen = ref(false)
const commandPaletteOpen = ref(false); const focusTaskId = ref<number | null>(null)

onMounted(async () => {
  if (auth.token) {
    store.bindRealtime(auth.token)
    try {
      await store.refreshAll()
    } catch (err) {
      store.pushToast(err instanceof ApiError ? err.message : '加载工作台失败', 'error')
    }
  }
})

onUnmounted(() => store.teardownRealtime())

function openCreateAgent() {
  editingAgent.value = null
  addAgentOpen.value = true
}

function openEditCredentials(agent: AgentOut) {
  editingAgent.value = agent
  addAgentOpen.value = true
}

async function openDmAndSwitch(agentId: number) {
  await store.openDmWithAgent(agentId)
  activeNav.value = 'chat'
  mobileNavOpen.value = false
}

async function jumpChannelAndSwitch(channelId: number) {
  await store.selectChannel(channelId)
  activeNav.value = 'chat'
}

async function onChannelModalUpdated(msg: string, selectId?: number) {
  store.pushToast(msg, 'success')
  await store.refreshAll()
  if (selectId) {
    await store.selectChannel(selectId)
    activeNav.value = 'chat'
  }
}

function openTaskFromPalette(taskId: number) {
  activeNav.value = 'chat'; rightTab.value = 'tasks'; drawerOpen.value = true
  focusTaskId.value = null
  nextTick(() => { focusTaskId.value = taskId })
}

function onLogout() {
  store.teardownRealtime()
  auth.logout()
}
</script>

<template>
  <div class="h-[100dvh] overflow-hidden flex flex-col md:flex-row bg-white text-[14px]">
    <AppNavRail
      :username="auth.user?.username || 'admin'"
      :active-nav="activeNav"
      :total-unread="store.totalUnread"
      :pending-count="store.pendingInteractions.length"
      :agent-count="store.agents.length"
      :is-muted="Boolean(store.activeChannel?.is_muted)"
      :ws-connected="ws.connected"
      :active-right-tab="rightTab"
      :drawer-open="drawerOpen"
      @select-nav="activeNav = $event"
      @open-tasks="drawerOpen = true; rightTab = 'tasks'"
      @open-context="drawerOpen = true; rightTab = 'ctx'"
      @toggle-mute="actions.onToggleMute"
      @open-settings="settingsOpen = true"
      @open-command-palette="commandPaletteOpen = true"
      @logout="onLogout"
    />

    <div class="flex-1 min-h-0 min-w-0 flex overflow-hidden relative">
      <template v-if="activeNav === 'chat'">
        <div :class="mobileNavOpen ? 'fixed inset-y-0 left-0 z-40 flex shadow-2xl md:static md:shadow-none' : 'hidden md:flex'">
          <SessionListPane
          :channels="store.channels"
          :agents="store.agents"
          :active-channel-id="store.activeChannelId"
          :unread-by-channel="store.unreadByChannel"
          :last-preview-by-channel="store.lastPreviewByChannel"
          :online-count="store.onlineAgentCount"
          @select-channel="store.selectChannel($event); mobileNavOpen = false"
          @open-dm="openDmAndSwitch"
          @open-create-channel="channelModalMode = 'create'; channelModalOpen = true"
          @open-add-agent="openCreateAgent"
          @edit-credentials="openEditCredentials"
        />
      </div>
      <div v-if="mobileNavOpen" class="fixed inset-0 bg-black/30 z-30 md:hidden" @click="mobileNavOpen = false" />

      <ChatStage
        ref="chatStageRef"
        :channel="store.activeChannel"
        :messages="store.messages"
        :agents="store.agents"
        :tasks="store.tasks"
        :interactions="store.interactions"
        :owner-name="auth.user?.username || 'Owner'"
        :has-more-messages="store.hasMoreMessages"
        :loading-older="store.loadingOlderMessages"
        @send="actions.onSendMessage"
        @load-older="store.loadOlderMessages()"
        @toggle-mute="actions.onToggleMute"
        @toggle-drawer="drawerOpen = !drawerOpen"
        @toggle-mobile-nav="mobileNavOpen = !mobileNavOpen"
        @open-add-member="channelModalMode = 'members'; channelModalOpen = true"
        @open-add-agent="openCreateAgent"
        @go-roles="activeNav = 'roles'"
        @open-vm-screen="openActiveChannelVm"
        @open-create-task="taskModalOpen = true"
        @open-secret="secretModalOpen = true"
        @stop-generating="actions.onStopGenerating"
        @clear-channel="actions.onClearChannel"
        @delete-channel="actions.onDeleteChannel"
        @choose-option="actions.onChooseOption"
        @pin-message="actions.onPinMessage"
        @delete-message="actions.onDeleteMessage"
        @retry-message="actions.onRetryMessage"
        @toast="store.pushToast($event.text, $event.tone)"
        @respond-interaction="actions.onRespondInteraction"
      />

        <div v-if="drawerOpen" class="fixed inset-0 bg-black/30 z-30 lg:hidden" @click="drawerOpen = false" />
        <RightDrawer
          :open="drawerOpen"
          :active-tab="rightTab"
          :channel-id="store.activeChannelId"
          :tasks="store.tasks"
          :muse-native-tasks="store.museNativeTasks"
          :muse-native-loading="store.museNativeLoading"
          :agents="store.agents"
          :channels="store.channels"
          :messages="store.messages"
          :context-bundle="store.contextBundle"
          :focus-task-id="focusTaskId"
          @close="drawerOpen = false"
          @change-tab="rightTab = $event"
          @pin-context="actions.onPinContext"
          @delete-context="actions.onDeleteContext"
          @refresh-context="store.activeChannelId && store.loadActiveChannelData(store.activeChannelId)"
          @toast="store.pushToast($event.text, $event.tone)"
          @cancel-task="actions.onCancelTask"
          @reassign-task="actions.onReassignTask"
          @refresh-muse-tasks="store.loadMuseNativeTasks()"
          @control-muse-task="actions.onControlMuseTask"
          @clear-expired-muse-tasks="actions.onClearExpiredMuseTasks"
          @preview-image="chatStageRef?.openLightbox($event)"
          @jump-message="chatStageRef?.jumpToMessage($event); if (drawerOpen) drawerOpen = false"
        />
      </template>

      <AgentDirectoryView
        v-else-if="activeNav === 'agents'"
        :agents="store.agents"
        :online-count="store.onlineAgentCount"
        @add-agent="openCreateAgent"
        @open-dm="openDmAndSwitch"
        @edit-agent="openEditCredentials"
        @cloud-login="openCloudBrowser($event, 'login')"
        @open-vm-screen="vmScreenAgent = $event"
        @open-workspace-files="workspaceFilesAgent = $event"
        @open-settings="settingsOpen = true"
        @go-roles="activeNav = 'roles'"
        @toast="store.pushToast($event.text, $event.tone)"
        @refreshed="store.refreshAll()"
      />

      <RoleGalleryView
        v-else-if="activeNav === 'roles'"
        :agents="store.agents"
        @applied="store.pushToast($event, 'success'); store.refreshAll()"
      />

      <ApprovalCenterView
        v-else-if="activeNav === 'approvals'"
        :interactions="store.interactions"
        :channels="store.channels"
        @respond="actions.onRespondInteraction"
        @jump-channel="jumpChannelAndSwitch"
      />
    </div>

    <MobileBottomNav
      :active-nav="activeNav"
      :total-unread="store.totalUnread"
      :pending-count="store.pendingInteractions.length"
      :agent-count="store.agents.length"
      :ws-connected="ws.connected"
      @select-nav="activeNav = $event; mobileNavOpen = false"
      @open-command-palette="commandPaletteOpen = true"
      @logout="onLogout"
    />

    <AddAgentModal :open="addAgentOpen" :editing-agent="editingAgent" :latest-handshaked-agent-id="store.latestHandshakedAgentId" :active-channel-id="store.activeChannelId" :channels="store.channels" @close="addAgentOpen = false" @saved="store.pushToast($event, 'success'); store.refreshAll()" @open-cloud-login="openCloudBrowser($event, 'login')" />
    <SecretDispatchModal :open="secretModalOpen" :channel="store.activeChannel" :agents="store.agents" @close="secretModalOpen = false" @sent="actions.onSecretSent" />
    <CloudLoginModal :agent="cloudLoginAgent" :mode="cloudLoginMode" @close="cloudLoginAgent = null" @captured="store.pushToast($event, 'success'); store.refreshAll()" />
    <VmScreenModal :agent="vmScreenAgent" :direct-agents="directAgents" :owner-name="auth.user?.username || 'Owner'" @close="vmScreenAgent = null" @switch-agent="vmScreenAgent = $event" @toast="store.pushToast($event.text, $event.tone)" />
    <WorkspaceFilesModal :agent="workspaceFilesAgent" @close="workspaceFilesAgent = null" @saved="store.pushToast($event, 'success'); store.refreshAll()" @toast="store.pushToast($event.text, $event.tone)" />
    <SettingsModal :open="settingsOpen" @close="settingsOpen = false" @toast="store.pushToast($event.text, $event.tone)" />
    <CreateChannelModal :open="channelModalOpen" :mode="channelModalMode" :channel="store.activeChannel" :agents="store.agents" @close="channelModalOpen = false" @updated="onChannelModalUpdated" />
    <CreateTaskModal :open="taskModalOpen" :channel="store.activeChannel" :agents="store.agents" @close="taskModalOpen = false" @created="store.pushToast($event, 'success'); store.activeChannelId && store.loadActiveChannelData(store.activeChannelId)" />

    <CommandPalette
      :open="commandPaletteOpen"
      :channels="store.channels"
      :agents="store.agents"
      :tasks="store.tasks"
      :active-channel-id="store.activeChannelId"
      @request-open="commandPaletteOpen = true"
      @close="commandPaletteOpen = false"
      @select-channel="jumpChannelAndSwitch"
      @open-dm="openDmAndSwitch"
      @open-task="openTaskFromPalette"
      @create-task="taskModalOpen = true"
      @create-channel="channelModalMode = 'create'; channelModalOpen = true"
      @add-agent="openCreateAgent"
      @open-settings="settingsOpen = true"
      @open-tasks="activeNav = 'chat'; rightTab = 'tasks'; drawerOpen = true"
      @open-vm="openActiveChannelVm"
      @set-nav="activeNav = $event"
    />

    <div class="fixed top-4 left-1/2 -translate-x-1/2 z-50 space-y-2 pointer-events-none">
      <div v-for="t in store.toasts" :key="t.id" class="px-4 py-2 rounded-lg text-white text-xs shadow-lg" :class="t.tone === 'error' ? 'bg-[#F54A45]' : t.tone === 'success' ? 'bg-[#2EA121]' : 'bg-[#1F2329]'">
        {{ t.text }}
      </div>
    </div>
  </div>
</template>
