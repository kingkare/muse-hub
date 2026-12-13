<script setup lang="ts">
import { ref, watch } from 'vue'
import { X, UserPlus, UserMinus } from 'lucide-vue-next'
import { channelApi } from '@/api/endpoints'
import { ApiError } from '@/api/client'
import type { AgentOut, ChannelOut } from '@/types/muse'

const props = defineProps<{
  open: boolean
  mode: 'create' | 'members'
  channel: ChannelOut | null
  agents: AgentOut[]
}>()

const emit = defineEmits<{
  (e: 'close'): void
  (e: 'updated', msg: string, selectId?: number): void
}>()

const slug = ref('')
const name = ref('')
const topic = ref('')
const maxHops = ref(6)
const initialMemberIds = ref<number[]>([])
const loading = ref(false)
const errorMsg = ref('')

watch(
  () => [props.open, props.mode, props.channel],
  () => {
    errorMsg.value = ''
    if (props.mode === 'members' && props.channel) {
      name.value = props.channel.name
      topic.value = props.channel.topic || ''
      maxHops.value = props.channel.max_hops || 6
    } else {
      slug.value = ''
      name.value = ''
      topic.value = ''
      maxHops.value = 6
      initialMemberIds.value = []
    }
  },
)

function toggleInitialMember(id: number) {
  if (initialMemberIds.value.includes(id)) {
    initialMemberIds.value = initialMemberIds.value.filter((x) => x !== id)
  } else {
    initialMemberIds.value = [...initialMemberIds.value, id]
  }
}

async function saveChannelMeta() {
  if (!props.channel) return
  loading.value = true
  errorMsg.value = ''
  try {
    const hops = Math.min(50, Math.max(1, Math.round(Number(maxHops.value) || 6)))
    maxHops.value = hops
    await channelApi.update(props.channel.id, {
      name: name.value.trim() || props.channel.name,
      topic: topic.value.trim(),
      max_hops: hops,
    })
    emit('updated', `已保存群设置（接力上限 ${hops} 次）`)
  } catch (err) {
    errorMsg.value = err instanceof ApiError ? err.message : '保存群设置失败'
  } finally {
    loading.value = false
  }
}

function memberRecord(agentId: number) {
  return props.channel?.members.find((m) => m.agent_id === agentId) || null
}

function isMember(agentId: number): boolean {
  return Boolean(memberRecord(agentId))
}

async function toggleAutoReply(agent: AgentOut) {
  if (!props.channel) return
  const rec = memberRecord(agent.id)
  if (!rec) return
  loading.value = true
  errorMsg.value = ''
  try {
    await channelApi.updateMember(props.channel.id, agent.id, !rec.auto_reply)
    emit('updated', !rec.auto_reply ? `@${agent.handle} 已开启自动接话` : `@${agent.handle} 已改为仅 @ 才响应`)
  } catch (err) {
    errorMsg.value = err instanceof ApiError ? err.message : '需要后端更新 v2 接口以切换自动接话'
  } finally {
    loading.value = false
  }
}

async function createChannel() {
  loading.value = true
  errorMsg.value = ''
  try {
    const ch = await channelApi.create({
      slug: slug.value.trim().toLowerCase(),
      name: name.value.trim(),
      topic: topic.value.trim(),
      max_hops: maxHops.value,
    })
    for (const aid of initialMemberIds.value) {
      await channelApi.addMember(ch.id, aid, true).catch(() => {})
    }
    emit('updated', `已创建群聊 ${ch.name}${initialMemberIds.value.length ? ` 并邀请 ${initialMemberIds.value.length} 位成员` : ''}`, ch.id)
    emit('close')
  } catch (err) {
    errorMsg.value = err instanceof ApiError ? err.message : '创建群聊失败'
  } finally {
    loading.value = false
  }
}

async function toggleMember(agent: AgentOut) {
  if (!props.channel) return
  loading.value = true
  errorMsg.value = ''
  try {
    if (isMember(agent.id)) {
      await channelApi.removeMember(props.channel.id, agent.id)
      emit('updated', `已将 @${agent.handle} 移出 ${props.channel.name}`)
    } else {
      await channelApi.addMember(props.channel.id, agent.id, true)
      emit('updated', `已拉入 @${agent.handle} 到 ${props.channel.name}`)
    }
  } catch (err) {
    errorMsg.value = err instanceof ApiError ? err.message : '成员操作失败'
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div v-if="open" class="fixed inset-0 bg-black/40 flex items-center justify-center p-4 z-50">
    <div class="w-full max-w-md rounded-xl bg-white shadow-2xl border border-[#DEE0E3] overflow-hidden">
      <div class="px-5 py-4 border-b border-[#EBEDF0] flex items-center justify-between">
        <h2 class="text-[15px] font-semibold text-[#1F2329]">
          {{ mode === 'create' ? '新建群聊并邀请成员' : `群设置与成员邀请 · ${channel?.name || ''}` }}
        </h2>
        <button class="text-[#8F959E] hover:text-[#1F2329] p-1" @click="emit('close')">
          <X class="w-4 h-4" />
        </button>
      </div>

      <form v-if="mode === 'create'" class="p-5 space-y-3 text-xs" @submit.prevent="createChannel">
        <div class="space-y-1">
          <label class="text-[#646A73] font-medium">频道标识（slug，小写字母/数字）</label>
          <input
            v-model="slug"
            required
            placeholder="dev-team"
            class="w-full px-3 py-2 rounded-md border border-[#DEE0E3] focus:outline-none focus:border-[#3370FF]"
          />
        </div>
        <div class="space-y-1">
          <label class="text-[#646A73] font-medium">群聊名称</label>
          <input
            v-model="name"
            required
            placeholder="研发攻坚群"
            class="w-full px-3 py-2 rounded-md border border-[#DEE0E3] focus:outline-none focus:border-[#3370FF]"
          />
        </div>
        <div class="grid grid-cols-3 gap-3">
          <div class="col-span-2 space-y-1">
            <label class="text-[#646A73] font-medium">群公告 / 主题</label>
            <input
              v-model="topic"
              placeholder="任务派发与协作讨论"
              class="w-full px-3 py-2 rounded-md border border-[#DEE0E3] focus:outline-none focus:border-[#3370FF]"
            />
          </div>
          <div class="space-y-1">
            <label class="text-[#646A73] font-medium">互聊上限</label>
            <input
              v-model.number="maxHops"
              type="number"
              min="1"
              max="50"
              class="w-full px-3 py-2 rounded-md border border-[#DEE0E3] focus:outline-none focus:border-[#3370FF]"
            />
          </div>
        </div>
        <div v-if="agents.length > 0" class="space-y-1.5">
          <label class="text-[#646A73] font-medium">同时邀请成员入群（可多选）</label>
          <div class="flex flex-wrap gap-1.5">
            <button
              v-for="a in agents"
              :key="a.id"
              type="button"
              class="px-2.5 py-1 rounded-full border text-[11px] transition"
              :class="initialMemberIds.includes(a.id) ? 'bg-[#3370FF] border-[#3370FF] text-white font-medium' : 'bg-[#F5F7FB] border-[#DCE5FA] text-[#4E5969] hover:border-[#3370FF]'"
              @click="toggleInitialMember(a.id)"
            >
              {{ a.display_name }} (@{{ a.handle }})
            </button>
          </div>
        </div>
        <p v-if="errorMsg" class="text-[#F54A45] bg-[#FEECEB] px-3 py-2 rounded-md">{{ errorMsg }}</p>
        <div class="flex justify-end gap-2 pt-2">
          <button type="button" class="px-3.5 py-1.5 rounded-md border border-[#DEE0E3] text-[#646A73]" @click="emit('close')">
            取消
          </button>
          <button type="submit" :disabled="loading" class="px-4 py-1.5 rounded-md bg-[#3370FF] hover:bg-[#2860E1] text-white font-medium">
            创建群聊
          </button>
        </div>
      </form>

      <div v-else class="p-4 space-y-3 text-xs max-h-[75vh] overflow-y-auto feishu-scroll">
        <form class="p-3 rounded-lg bg-[#F7F9FF] border border-[#DCE5FA] space-y-2.5" @submit.prevent="saveChannelMeta">
          <div class="font-medium text-[#1F2329]">群名称、接力上限与群备注</div>
          <div class="grid grid-cols-3 gap-2">
            <div class="col-span-2 space-y-1">
              <label class="text-[11px] text-[#646A73]">群聊名称</label>
              <input v-model="name" placeholder="群聊名称" class="w-full px-2.5 py-1.5 rounded border border-[#DEE0E3] bg-white focus:outline-none focus:border-[#3370FF]" />
            </div>
            <div class="space-y-1">
              <label class="text-[11px] text-[#646A73]">接力上限 (1-50)</label>
              <input v-model.number="maxHops" type="number" min="1" max="50" class="w-full px-2.5 py-1.5 rounded border border-[#DEE0E3] bg-white focus:outline-none focus:border-[#3370FF]" />
            </div>
          </div>
          <div class="flex items-center gap-1.5 flex-wrap">
            <span class="text-[11px] text-[#8F959E]">快捷设置接力次数：</span>
            <button v-for="n in [2, 6, 12, 20, 50]" :key="n" type="button" class="px-2 py-0.5 rounded-full text-[11px] border transition" :class="maxHops === n ? 'bg-[#3370FF] border-[#3370FF] text-white font-medium' : 'bg-white border-[#DEE0E3] text-[#4E5969] hover:border-[#3370FF]'" @click="maxHops = n">{{ n }} 次</button>
          </div>
          <div class="flex gap-2">
            <input v-model="topic" placeholder="填写群备注 / 公告（如：负责服务器巡检与代码评审）" class="flex-1 px-2.5 py-1.5 rounded border border-[#DEE0E3] bg-white focus:outline-none focus:border-[#3370FF]" />
            <button type="submit" :disabled="loading" class="px-3 py-1.5 rounded bg-[#3370FF] hover:bg-[#2860E1] text-white font-medium shrink-0">保存设置</button>
          </div>
        </form>
        <div class="font-medium text-[#646A73] px-0.5">邀请 / 移出成员与单群自动接话</div>
        <p v-if="errorMsg" class="text-[#F54A45] bg-[#FEECEB] px-3 py-2 rounded-md">{{ errorMsg }}</p>
        <div v-if="agents.length === 0" class="py-8 text-center text-[#8F959E]">暂无智能体成员，请先添加成员</div>
        <div
          v-for="a in agents"
          :key="a.id"
          class="flex items-center justify-between px-3 py-2 rounded-lg border border-[#EBEDF0]"
        >
          <div class="min-w-0">
            <div class="font-medium text-[#1F2329] truncate">{{ a.display_name }} (@{{ a.handle }})</div>
            <div class="text-[#8F959E]">{{ a.transport }} · {{ a.status }}</div>
          </div>
          <div class="flex items-center gap-1.5 shrink-0">
            <button
              v-if="isMember(a.id)"
              :disabled="loading"
              :title="memberRecord(a.id)?.auto_reply ? '当前可自动接话，点击改为仅 @ 才响应' : '当前仅 @ 才响应，点击开启自动接话'"
              class="px-2 py-1.5 rounded-md text-[11px] font-medium border transition"
              :class="memberRecord(a.id)?.auto_reply ? 'border-[#BFD5FF] bg-[#EBF2FF] text-[#3370FF]' : 'border-[#DEE0E3] bg-[#F5F6F7] text-[#8F959E]'"
              @click="toggleAutoReply(a)"
            >
              {{ memberRecord(a.id)?.auto_reply ? '自动接话' : '仅 @ 响应' }}
            </button>
            <button
              :disabled="loading"
              class="px-2.5 py-1.5 rounded-md font-medium inline-flex items-center gap-1 shrink-0 whitespace-nowrap"
              :class="
                isMember(a.id)
                  ? 'border border-[#DEE0E3] text-[#646A73] hover:text-[#F54A45] hover:border-[#F54A45]'
                  : 'bg-[#3370FF] hover:bg-[#2860E1] text-white'
              "
              @click="toggleMember(a)"
            >
              <UserMinus v-if="isMember(a.id)" class="w-3.5 h-3.5" />
              <UserPlus v-else class="w-3.5 h-3.5" />
              {{ isMember(a.id) ? '移出' : '拉入' }}
            </button>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>
