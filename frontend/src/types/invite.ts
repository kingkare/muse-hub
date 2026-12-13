export type InviteStatus = 'active' | 'used' | 'expired' | 'disabled'

export interface InviteCodeOut {
  id: number
  code: string
  note: string
  max_uses: number
  used_count: number
  remaining_uses: number
  status: InviteStatus
  expires_at: string | null
  last_used_at: string | null
  disabled: boolean
  created_at: string
}

export interface InviteCodeCreate {
  max_uses?: number
  expires_in_days?: number | null
  note?: string
}

export interface InviteCodeUpdate {
  disabled?: boolean
  note?: string
}
