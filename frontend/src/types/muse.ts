export interface UserOut {
  id: number
  username: string
  role: 'admin' | 'member'
}

export interface LoginData {
  access_token: string
  token_type: string
  user: UserOut
}

export type AgentTransport =
  | 'hosted'
  | 'muse_direct'
  | 'external_mcp'
  | 'external_poll'
  | 'external_ws'

export type AgentStatus =
  | 'pending_handshake'
  | 'idle'
  | 'thinking'
  | 'working'
  | 'discussing'
  | 'waiting_human'
  | 'auth_expired'
  | 'offline'

export interface AgentOut {
  id: number
  handle: string
  display_name: string
  role: string
  system_prompt: string
  transport: AgentTransport
  model_id: string | null
  capabilities: string[]
  status: AgentStatus
  has_muse_cookie: boolean
  muse_proxy_url: string | null
  muse_session_id: string | null
  session_mode?: 'side_chat' | 'main' | 'custom'
  proactive_target?: 'dm' | 'general' | 'selected' | 'off'
  proactive_channel_id?: number | null
  persona_synced_at?: string | null
  approval_policy: 'manual' | 'yolo'
  handshaked_at: string | null
  current_task_id: number | null
  current_step: string | null
  progress: number
  last_heartbeat_at: string | null
  created_at: string
}

export interface AgentCreated extends AgentOut {
  agent_token: string
  bootstrap_snippet: string
  bootstrap_prompt: string
}

export interface AgentTokenOut {
  agent_id: number
  agent_token: string
  token_type: string
  bootstrap_prompt: string
}

export interface ChannelMemberOut {
  id: number
  agent_id: number
  handle: string
  display_name: string
  auto_reply: boolean
  joined_at: string
}

export interface ChannelOut {
  id: number
  slug: string
  name: string
  topic: string
  channel_type: 'group' | 'dm'
  dm_agent_id: number | null
  is_muted: boolean
  max_hops: number
  created_at: string
  members: ChannelMemberOut[]
}

export interface MessageChoiceWidget {
  id?: string | null
  options: string[]
  selected?: string | null
}

export interface MessageAttachment {
  file_id: string
  url: string
  filename: string
  mime: string
  kind: 'image' | 'video' | 'audio' | 'file'
  size: number
  source?: 'vm_direct'
}

export interface SecretReceiptMeta {
  target_agent_id: number
  target_handle: string
  label: string
  masked_account?: string | null
}

export interface MetaPresentationCard {
  id?: string | null
  kind?: string | null
  title?: string | null
  subtitle?: string | null
  url?: string | null
  status?: string | null
}

export interface MessageMeta {
  choices?: MessageChoiceWidget[]
  attachments?: MessageAttachment[]
  secret_receipt?: SecretReceiptMeta
  card?: MetaPresentationCard | null
  retry_message_id?: number
  failed_agent_id?: number
  proactive_push?: boolean
}

export interface MessageOut {
  id: number
  channel_id: number
  thread_id: number | null
  sender_type: 'human' | 'agent' | 'system'
  sender_id: number | null
  sender_name: string
  msg_type: 'chat' | 'task_card' | 'progress' | 'approval' | 'system' | 'secret_receipt'
  content: string
  mentions: string[]
  task_id: number | null
  hop_count: number
  created_at: string
  meta?: MessageMeta
}

export interface AgentRunStepOut {
  id: number
  run_id: number
  step_no: number
  kind: string
  detail: Record<string, unknown>
  created_at: string
}

export interface AgentRunOut {
  id: number
  channel_id: number
  trigger_message_id: number
  task_id: number | null
  agent_id: number
  trigger_type: string
  status: string
  hop_count: number
  error_detail: string | null
  started_at: string | null
  finished_at: string | null
  created_at: string
  steps: AgentRunStepOut[]
}

export interface TaskEventOut {
  id: number
  task_id: number
  event_type: string
  actor: string
  detail: Record<string, unknown>
  created_at: string
}

export interface TaskOut {
  id: number
  channel_id: number
  parent_task_id: number | null
  title: string
  instruction: string
  expected_output: string | null
  acceptance_criteria: string[]
  required_tags: string[]
  assignee_agent_id: number | null
  status: 'pending' | 'running' | 'waiting_human' | 'done' | 'failed' | 'cancelled'
  priority: 'low' | 'normal' | 'high' | 'urgent'
  progress: number
  current_step: string | null
  result_summary: string | null
  error_detail: string | null
  lease_expires_at: string | null
  created_by: string
  created_at: string
  updated_at: string
  agent_runs?: AgentRunOut[]
  events?: TaskEventOut[]
}

export interface InteractionChoice {
  choice_id: string
  label: string
  kind?: string | null
  scope?: string | Record<string, unknown> | null
}

export interface InteractionOut {
  id: number
  channel_id: number
  message_id: number
  task_id: number | null
  agent_id: number
  kind: 'approval' | 'external_action' | 'muse_native_approval'
  external_approval_id: string | null
  choices: InteractionChoice[]
  title: string
  description: string
  action_url: string | null
  status: 'pending' | 'approved' | 'rejected' | 'continued' | 'expired'
  decision_choice: string | null
  decision_note: string | null
  expires_at: string
  resolved_by: string | null
  resolved_at: string | null
  created_at: string
}

export interface ContextItemOut {
  id: number
  channel_id: number
  thread_id: number | null
  agent_id: number | null
  kind: string
  content: string
  trust: string
  source_message_ids: number[]
  superseded_by: number | null
  pinned: boolean
  created_at: string
}

export interface ContextBundleOut {
  channel_id: number
  channel_type: string
  thread_id: number | null
  summary: ContextItemOut | null
  tier1: ContextItemOut[]
  tier2: Record<string, unknown>[]
  tier3: MessageOut[]
}

export interface PageData<T> {
  items: T[]
  total: number
  page: number
  page_size: number
  has_more?: boolean
}

export interface CloudLoginStatusOut {
  active: boolean
  agent_id: number
  status: 'idle' | 'starting' | 'waiting_login' | 'captured' | 'failed' | 'closed'
  message: string
  session_token: string | null
  vnc_url: string | null
  has_profile: boolean
}

export interface MuseNativeTaskOut {
  job_id: string
  title: string
  schedule_key: string
  mode: string
  enabled: boolean
  next_run_at_utc: number | null
  timezone: string
  pausable: boolean
  agent_id: number
  agent_handle: string
  agent_name: string
}

export interface VmBrowserTaskItem {
  task_id: string
  owner_kind: string
  page_title: string
  current_url: string
  domain?: string
  control_owner: string
}

export interface VmScreenStatusOut {
  active: boolean
  agent_id: number
  task_id: string | null
  control_owner: string
  current_url: string
  page_title: string
  width: number
  height: number
  vnc_url: string | null
  session_token: string | null
  tasks?: VmBrowserTaskItem[]
}

export interface VmFileEntry {
  path: string
  name: string
  size: number
  kind: string
  is_dir: boolean
  modified_at?: string | number | null
}

export interface NotificationSettingsOut {
  webhook_url: string
  webhook_type: 'auto' | 'feishu' | 'wecom' | 'bark' | 'generic'
  webhook_events: string[]
  default_proxy?: string
  openai_api_key?: string
}

export interface ScheduledJobOut {
  id: number
  channel_id: number
  target_agent_id: number | null
  destination_type?: 'main' | 'dm' | 'group'
  destination_channel_id?: number | null
  title: string
  prompt: string
  schedule_type: 'once' | 'interval' | 'daily'
  run_at: string | null
  interval_seconds: number | null
  daily_time: string | null
  timezone: string
  enabled: boolean
  next_run_at: string | null
  last_run_at: string | null
  last_status: 'ok' | 'error' | null
  last_error?: string | null
  created_at: string
}

export interface LiveRunStepOut {
  id: number
  step_no: number
  kind: string
  detail: Record<string, unknown>
  created_at: string | null
}

export interface LiveRunItemOut {
  run_id: number
  agent_id: number
  handle: string
  status: string
  current_step: string
  started_at: string | null
  elapsed_seconds: number
  stalled: boolean
  recent_steps: LiveRunStepOut[]
}

export interface AgentMuseQuotaOut {
  agent_id: number
  subscription_type: string | null
  tier_id: string | null
  tier_name: string | null
  is_paid: boolean
  percent_used: number | null
  resets_at: number | null
  quota_status: string | null
  status_subtitle: string | null
  usage_row_label: string | null
  usage_row_value_label: string | null
  topup_balance: number | null
  topup_total: number | null
  topup_row_label: string | null
  topup_row_value_label: string | null
  entry_point_cta_label: string | null
}

export interface AgentMuseQuotaRowOut {
  agent_id: number
  handle: string
  display_name: string
  ok: boolean
  error_code: string | null
  quota: AgentMuseQuotaOut | null
}

export interface AgentMuseInviteRewardOut {
  title: string | null
  body: string | null
}

export interface AgentMuseInviteOut {
  agent_id: number
  invite_state: string | null
  code: string | null
  invite_link: string | null
  max_uses: number | null
  use_count: number | null
  uses_remaining: number | null
  share_text: string | null
  story_share_text: string | null
  can_share_to_story: boolean
  has_redeemed_invite_code: boolean
  title: string | null
  subtitle: string | null
  reward: AgentMuseInviteRewardOut | null
}

export interface AgentMuseInviteRowOut {
  agent_id: number
  handle: string
  display_name: string
  ok: boolean
  error_code: string | null
  invite: AgentMuseInviteOut | null
}



export interface AgentHealthResultOut {
  agent_id: number
  handle: string
  ok: boolean
  latency_ms: number
  status: string
  error: string | null
  refreshed?: boolean
}

export interface MetaSessionItem {
  session_id: string
  title: string
  snippet: string
  is_primary: boolean
  updated_at_ms: number
}

export interface RolePresetOut {
  id: number
  key: string
  label: string
  role: string
  default_name: string
  tagline: string
  tags: string[]
  accent: string
  prompt: string
  created_at: string
}
