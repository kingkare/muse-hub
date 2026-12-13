import { apiRequest } from './client'
import type { PageData } from '@/types/muse'
import type { InviteCodeCreate, InviteCodeOut, InviteCodeUpdate } from '@/types/invite'

export const inviteCodeApi = {
  list: (page = 1, pageSize = 20) =>
    apiRequest<PageData<InviteCodeOut>>(
      `/api/invite-codes?page=${page}&page_size=${pageSize}`,
    ),
  create: (payload: InviteCodeCreate) =>
    apiRequest<InviteCodeOut>('/api/invite-codes', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  update: (id: number, payload: InviteCodeUpdate) =>
    apiRequest<InviteCodeOut>(`/api/invite-codes/${id}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
}
