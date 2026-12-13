import { apiRequest, getStoredToken } from './client'
import type {
  AgentCreated,
  AgentHealthResultOut,
  AgentMuseInviteOut,
  AgentMuseInviteRowOut,
  AgentMuseQuotaOut,
  AgentMuseQuotaRowOut,
  AgentOut,
  AgentTokenOut,
  ChannelMemberOut,
  ChannelOut,
  CloudLoginStatusOut,
  ContextBundleOut,
  ContextItemOut,
  InteractionOut,
  LiveRunItemOut,
  LoginData,
  MessageAttachment,
  MessageOut,
  MetaSessionItem,
  MuseNativeTaskOut,
  NotificationSettingsOut,
  PageData,
  RolePresetOut,
  ScheduledJobOut,
  TaskOut,
  UserOut,
  VmFileEntry,
  VmScreenStatusOut,
} from '@/types/muse'

export const authApi = {
  login: (username: string, password: string) =>
    apiRequest<LoginData>('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify({ username, password }),
    }),
  me: () => apiRequest<UserOut>('/api/auth/me'),
  changePassword: (oldPassword: string, newPassword: string) =>
    apiRequest<{ changed: boolean }>('/api/auth/change-password', {
      method: 'POST',
      body: JSON.stringify({ old_password: oldPassword, new_password: newPassword }),
    }),
  createTicket: (purpose: 'ws' | 'download' = 'ws') =>
    apiRequest<{ ticket: string; purpose: string; expires_in_seconds: number }>('/api/auth/ticket', {
      method: 'POST',
      body: JSON.stringify({ purpose }),
    }),
}

export const agentApi = {
  list: (page = 1, pageSize = 100) =>
    apiRequest<PageData<AgentOut>>(`/api/agents?page=${page}&page_size=${pageSize}`),
  create: (body: Record<string, unknown>) =>
    apiRequest<AgentCreated>('/api/agents', { method: 'POST', body: JSON.stringify(body) }),
  update: (id: number, body: Record<string, unknown>) =>
    apiRequest<AgentOut>(`/api/agents/${id}`, { method: 'PATCH', body: JSON.stringify(body) }),
  updateMuseCredentials: (id: number, body: Record<string, unknown>) =>
    apiRequest<AgentOut>(`/api/agents/${id}/muse-credentials`, {
      method: 'PUT',
      body: JSON.stringify(body),
    }),
  rotateToken: (id: number) =>
    apiRequest<AgentTokenOut>(`/api/agents/${id}/rotate-token`, { method: 'POST' }),
  promptPreview: (id: number, channelId?: number) =>
    apiRequest<{ agent_id: number; prompt: string }>(
      `/api/agents/${id}/prompt-preview${channelId ? `?channel_id=${channelId}` : ''}`,
    ),
  remove: (id: number) => apiRequest<{ id: number; deleted: boolean }>(`/api/agents/${id}`, { method: 'DELETE' }),
  healthCheck: (autoRefresh = true) =>
    apiRequest<{ results: AgentHealthResultOut[]; checked: number }>('/api/agents/health-check', {
      method: 'POST',
      body: JSON.stringify({ auto_refresh: autoRefresh }),
    }),
  getMuseQuota: (id: number) =>
    apiRequest<AgentMuseQuotaOut>(`/api/agents/${id}/muse-quota`),
  listMuseQuotas: () =>
    apiRequest<AgentMuseQuotaRowOut[]>('/api/agents/muse-quotas'),
  getMuseInvite: (id: number) =>
    apiRequest<AgentMuseInviteOut>(`/api/agents/${id}/muse-invite`),
  generateMuseInvite: (id: number) =>
    apiRequest<AgentMuseInviteOut>(`/api/agents/${id}/muse-invite/generate`, { method: 'POST' }),
  listMuseInvites: () =>
    apiRequest<AgentMuseInviteRowOut[]>('/api/agents/muse-invites'),
  listMetaSessions: (id: number) =>
    apiRequest<{ agent_id: number; sessions: MetaSessionItem[] }>(`/api/agents/${id}/meta-sessions`),
}

export const channelApi = {
  list: (page = 1, pageSize = 100) =>
    apiRequest<PageData<ChannelOut>>(`/api/channels?page=${page}&page_size=${pageSize}`),
  create: (body: { slug: string; name: string; topic?: string; max_hops?: number }) =>
    apiRequest<ChannelOut>('/api/channels', { method: 'POST', body: JSON.stringify(body) }),
  update: (channelId: number, body: { name?: string; topic?: string; max_hops?: number }) =>
    apiRequest<ChannelOut>(`/api/channels/${channelId}`, { method: 'PATCH', body: JSON.stringify(body) }),
  remove: (channelId: number) =>
    apiRequest<{ id: number; deleted: boolean }>(`/api/channels/${channelId}`, { method: 'DELETE' }),
  clearMessages: (channelId: number, keepPinnedContext = true) =>
    apiRequest<{ cleared: number }>(`/api/channels/${channelId}/clear-messages`, {
      method: 'POST',
      body: JSON.stringify({ keep_pinned_context: keepPinnedContext }),
    }),
  getOrCreateDm: (agentId: number) =>
    apiRequest<ChannelOut>(`/api/channels/dm/${agentId}`, { method: 'POST' }),
  addMember: (channelId: number, agentId: number, autoReply = true) =>
    apiRequest<ChannelMemberOut>(`/api/channels/${channelId}/members`, {
      method: 'POST',
      body: JSON.stringify({ agent_id: agentId, auto_reply: autoReply }),
    }),
  updateMember: (channelId: number, agentId: number, autoReply: boolean) =>
    apiRequest<ChannelMemberOut>(`/api/channels/${channelId}/members/${agentId}`, {
      method: 'PATCH',
      body: JSON.stringify({ auto_reply: autoReply }),
    }),
  removeMember: (channelId: number, agentId: number) =>
    apiRequest<{ id: number }>(`/api/channels/${channelId}/members/${agentId}`, { method: 'DELETE' }),
  setMute: (channelId: number, muted: boolean) =>
    apiRequest<ChannelOut & { cancelled_runs: number }>(`/api/channels/${channelId}/mute`, {
      method: 'POST',
      body: JSON.stringify({ muted }),
    }),
  stopGenerating: (channelId: number, agentId?: number) =>
    apiRequest<{ channel_id: number; cancelled_run_ids: number[] }>(`/api/channels/${channelId}/stop-generating`, {
      method: 'POST',
      body: JSON.stringify(agentId ? { agent_id: agentId } : {}),
    }),
  listMessages: (channelId: number, page = 1, pageSize = 100, afterId?: number, beforeId?: number) => {
    const q = new URLSearchParams({ page: String(page), page_size: String(pageSize) })
    if (afterId) q.set('after_id', String(afterId))
    if (beforeId) q.set('before_id', String(beforeId))
    return apiRequest<PageData<MessageOut>>(`/api/channels/${channelId}/messages?${q.toString()}`)
  },
  exportUrl: (channelId: number) => {
    const token = getStoredToken()
    const q = new URLSearchParams({ format: 'markdown' })
    if (token) q.set('token', token)
    return `/api/channels/${channelId}/export?${q.toString()}`
  },
  postMessage: (
    channelId: number,
    content: string,
    dispatchMode: 'chat' | 'discuss' | 'task' = 'chat',
    attachmentIds: string[] = [],
  ) =>
    apiRequest<MessageOut>(`/api/channels/${channelId}/messages`, {
      method: 'POST',
      body: JSON.stringify({
        content,
        dispatch_mode: dispatchMode,
        ...(attachmentIds.length ? { attachment_ids: attachmentIds } : {}),
      }),
    }),
  retryMessage: (channelId: number, messageId: number, agentId?: number) =>
    apiRequest<{ triggered_agent_ids: number[] }>(`/api/channels/${channelId}/messages/${messageId}/retry`, {
      method: 'POST',
      body: JSON.stringify(agentId ? { agent_id: agentId } : {}),
    }),
  secretDispatch: (
    channelId: number,
    body: { target_agent_id: number; label: string; account?: string; secret: string; note?: string },
  ) =>
    apiRequest<MessageOut>(`/api/channels/${channelId}/secret-dispatch`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  getContext: (channelId: number) => apiRequest<ContextBundleOut>(`/api/channels/${channelId}/context`),
  pinContext: (channelId: number, content: string, kind: 'decision' | 'fact' = 'decision') =>
    apiRequest<ContextItemOut>(`/api/channels/${channelId}/context`, {
      method: 'POST',
      body: JSON.stringify({ content, kind, trust: 'high', pinned: true }),
    }),
  deleteContext: (channelId: number, itemId: number) =>
    apiRequest<{ id: number; deleted: boolean }>(`/api/channels/${channelId}/context/${itemId}`, {
      method: 'DELETE',
    }),
  updateContext: (channelId: number, itemId: number, body: { content?: string; kind?: 'decision' | 'fact' }) =>
    apiRequest<ContextItemOut>(`/api/channels/${channelId}/context/${itemId}`, {
      method: 'PATCH',
      body: JSON.stringify(body),
    }),
  summarizeContext: (channelId: number) =>
    apiRequest<ContextItemOut>(`/api/channels/${channelId}/context/summarize`, { method: 'POST', body: '{}' }),
  contextHistory: (channelId: number) =>
    apiRequest<{ items: ContextItemOut[]; total: number }>(`/api/channels/${channelId}/context/history`),
  burnMemory: (
    channelId: number,
    body: { item_ids: number[]; include_summary: boolean; agent_ids: number[]; target_file?: 'MEMORY.md' | 'USER.md'; backup_before_burn?: boolean },
  ) =>
    apiRequest<{ target_file: string; item_count: number; burned_agent_ids: number[]; failed: number[]; backups?: Array<{ agent_id: number; path: string }> }>(
      `/api/channels/${channelId}/context/burn-memory`,
      { method: 'POST', body: JSON.stringify(body) },
    ),
  liveStatus: (channelId: number) =>
    apiRequest<{ channel_id: number; items: LiveRunItemOut[]; total: number }>(`/api/channels/${channelId}/live-status`),
}

export const taskApi = {
  list: (channelId?: number, page = 1, pageSize = 50) => {
    const q = new URLSearchParams({ page: String(page), page_size: String(pageSize) })
    if (channelId) q.set('channel_id', String(channelId))
    return apiRequest<PageData<TaskOut>>(`/api/tasks?${q.toString()}`)
  },
  detail: (taskId: number) => apiRequest<TaskOut>(`/api/tasks/${taskId}`),
  create: (body: Record<string, unknown>) =>
    apiRequest<TaskOut>('/api/tasks', { method: 'POST', body: JSON.stringify(body) }),
  update: (taskId: number, body: Record<string, unknown>) =>
    apiRequest<TaskOut>(`/api/tasks/${taskId}`, { method: 'PATCH', body: JSON.stringify(body) }),
  listMuseNative: (channelId?: number) => {
    const q = channelId ? `?channel_id=${channelId}` : ''
    return apiRequest<{ items: MuseNativeTaskOut[] }>(`/api/tasks/muse-native${q}`)
  },
  controlMuseNative: (agentId: number, jobId: string, action: 'pause' | 'resume' | 'run' | 'delete') =>
    apiRequest<{ ok: boolean }>(`/api/tasks/muse-native/${agentId}/${encodeURIComponent(jobId)}/${action}`, {
      method: 'POST',
    }),
}

export const interactionApi = {
  list: (status?: string, channelId?: number, page = 1, pageSize = 50) => {
    const q = new URLSearchParams({ page: String(page), page_size: String(pageSize) })
    if (status) q.set('status', status)
    if (channelId) q.set('channel_id', String(channelId))
    return apiRequest<PageData<InteractionOut>>(`/api/interactions?${q.toString()}`)
  },
  respond: (
    id: number,
    body: { action: 'approve' | 'reject' | 'continue' | 'decide'; choice_id?: string; note?: string; pin?: string },
  ) => apiRequest<InteractionOut>(`/api/interactions/${id}/respond`, { method: 'POST', body: JSON.stringify(body) }),
}

export const cloudLoginApi = {
  start: (agentId: number, mode: 'login' | 'browse' = 'login', resetProfile = false) =>
    apiRequest<CloudLoginStatusOut>(
      `/api/agents/${agentId}/cloud-login/start?mode=${mode}&reset_profile=${resetProfile ? 'true' : 'false'}`,
      { method: 'POST' },
    ),
  status: (agentId: number) =>
    apiRequest<CloudLoginStatusOut>(`/api/agents/${agentId}/cloud-login/status`),
  stop: (agentId: number) =>
    apiRequest<CloudLoginStatusOut>(`/api/agents/${agentId}/cloud-login/stop`, { method: 'POST' }),
  refresh: (agentId: number) =>
    apiRequest<{ ok: boolean; agent_id: number }>(`/api/agents/${agentId}/cloud-login/refresh`, { method: 'POST' }),
  typeText: (agentId: number, text: string, pressEnter = false) =>
    apiRequest<{ ok: boolean }>(`/api/agents/${agentId}/cloud-login/type`, {
      method: 'POST',
      body: JSON.stringify({ text, press_enter: pressEnter }),
    }),
}

export const mediaApi = {
  upload: (file: File) => {
    const form = new FormData()
    form.append('file', file)
    return apiRequest<MessageAttachment>('/api/media/upload', { method: 'POST', body: form })
  },
}

export const messageApi = {
  choose: (messageId: number, option: string, widgetId?: string | null) =>
    apiRequest<MessageOut>(`/api/messages/${messageId}/choose`, {
      method: 'POST',
      body: JSON.stringify({ option, widget_id: widgetId ?? null }),
    }),
  remove: (messageId: number) =>
    apiRequest<{ id: number; deleted: boolean }>(`/api/messages/${messageId}`, { method: 'DELETE' }),
}

export const vmScreenApi = {
  start: (agentId: number, taskId?: string) =>
    apiRequest<VmScreenStatusOut>(
      `/api/agents/${agentId}/vm-screen/start${taskId ? `?task_id=${encodeURIComponent(taskId)}` : ''}`,
      { method: 'POST' },
    ),
  status: (agentId: number) =>
    apiRequest<VmScreenStatusOut>(`/api/agents/${agentId}/vm-screen/status`),
  takeover: (agentId: number) =>
    apiRequest<VmScreenStatusOut>(`/api/agents/${agentId}/vm-screen/takeover`, { method: 'POST' }),
  release: (agentId: number, closeBrowser = false) =>
    apiRequest<VmScreenStatusOut>(`/api/agents/${agentId}/vm-screen/release`, {
      method: 'POST',
      body: JSON.stringify({ close_browser: closeBrowser }),
    }),
  clipboard: (agentId: number, text: string) =>
    apiRequest<{ ok: boolean; length: number }>(`/api/agents/${agentId}/vm-screen/clipboard`, {
      method: 'POST',
      body: JSON.stringify({ text }),
    }),
}

export const workspaceApi = {
  readFiles: (agentId: number) =>
    apiRequest<{ agent_id: number; files: Record<string, string> }>(`/api/agents/${agentId}/workspace-files`),
  writeFiles: (agentId: number, files: Record<string, string>) =>
    apiRequest<{ agent_id: number; files: string[] }>(`/api/agents/${agentId}/workspace-files`, {
      method: 'PUT',
      body: JSON.stringify({ files }),
    }),
  burnPersona: (agentId: number, body: { label: string; role: string; tagline?: string; prompt: string; write_team_rules?: boolean; backup_before_burn?: boolean }) =>
    apiRequest<{ agent_id: number; written_files: string[]; backups?: string[]; persona_synced_at: string }>(`/api/agents/${agentId}/burn-persona`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  syncUserProfile: (
    content: string,
    options?: { target_file?: 'USER.md' | 'AGENTS.md'; backup_before_burn?: boolean; agent_ids?: number[] },
  ) =>
    apiRequest<{ target_file?: string; synced_agent_ids: number[]; failed: number[]; backups?: Array<{ agent_id: number; path: string }> }>(
      '/api/agents/sync-user-profile',
      { method: 'POST', body: JSON.stringify({ content, ...(options || {}) }) },
    ),
  listVmFiles: (agentId: number, subdir = 'your_files') =>
    apiRequest<{ agent_id: number; subdir: string; files: VmFileEntry[] }>(
      `/api/agents/${agentId}/vm-files?subdir=${encodeURIComponent(subdir)}`,
    ),
  downloadVmFileUrl: (agentId: number, path: string) => {
    const token = getStoredToken()
    const q = new URLSearchParams({ path })
    if (token) q.set('token', token)
    return `/api/agents/${agentId}/vm-files/download?${q.toString()}`
  },
  uploadVmFile: (agentId: number, file: File, subdir = 'your_files') => {
    const form = new FormData()
    form.append('file', file)
    form.append('subdir', subdir)
    return apiRequest<{ ok: boolean; path: string; name: string; size: number }>(
      `/api/agents/${agentId}/vm-files/upload`,
      { method: 'POST', body: form },
    )
  },
  deleteVmFile: (agentId: number, path: string) =>
    apiRequest<{ agent_id: number; deleted: boolean }>(
      `/api/agents/${agentId}/vm-files?path=${encodeURIComponent(path)}`,
      { method: 'DELETE' },
    ),
}

export const scheduledJobApi = {
  list: (channelId?: number) =>
    apiRequest<PageData<ScheduledJobOut>>(
      `/api/scheduled-jobs?page=1&page_size=50${channelId ? `&channel_id=${channelId}` : ''}`,
    ),
  create: (body: Record<string, unknown>) =>
    apiRequest<ScheduledJobOut>('/api/scheduled-jobs', { method: 'POST', body: JSON.stringify(body) }),
  update: (jobId: number, body: Record<string, unknown>) =>
    apiRequest<ScheduledJobOut>(`/api/scheduled-jobs/${jobId}`, { method: 'PATCH', body: JSON.stringify(body) }),
  runNow: (jobId: number) =>
    apiRequest<ScheduledJobOut>(`/api/scheduled-jobs/${jobId}/run-now`, { method: 'POST' }),
  remove: (jobId: number) =>
    apiRequest<{ id: number; deleted: boolean }>(`/api/scheduled-jobs/${jobId}`, { method: 'DELETE' }),
}

export const rolePresetApi = {
  list: () => apiRequest<PageData<RolePresetOut>>('/api/role-presets?page=1&page_size=100'),
  create: (body: Record<string, unknown>) =>
    apiRequest<RolePresetOut>('/api/role-presets', { method: 'POST', body: JSON.stringify(body) }),
  update: (id: number, body: Record<string, unknown>) =>
    apiRequest<RolePresetOut>(`/api/role-presets/${id}`, { method: 'PUT', body: JSON.stringify(body) }),
  remove: (id: number) => apiRequest<{ id: number; deleted: boolean }>(`/api/role-presets/${id}`, { method: 'DELETE' }),
}

export const settingsApi = {
  get: () => apiRequest<NotificationSettingsOut>('/api/settings'),
  update: (patch: Partial<NotificationSettingsOut>) =>
    apiRequest<NotificationSettingsOut>('/api/settings', { method: 'PUT', body: JSON.stringify(patch) }),
  rotateApiKey: () =>
    apiRequest<{ openai_api_key: string; token_type: string }>('/api/settings/rotate-api-key', { method: 'POST' }),
  testWebhook: () =>
    apiRequest<{ delivered: boolean; event_type: string }>('/api/settings/test-webhook', { method: 'POST' }),
  checkNetwork: (proxyUrl?: string) =>
    apiRequest<{
      proxy_used: boolean
      ok: boolean
      targets: Array<{ name: string; ok: boolean; status_code: number | null; latency_ms: number; error: string }>
    }>('/api/settings/check-network', {
      method: 'POST',
      body: JSON.stringify(proxyUrl !== undefined ? { proxy_url: proxyUrl } : {}),
    }),
}
