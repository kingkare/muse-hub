<script setup lang="ts">
import { ref, watch } from 'vue'
import { X } from 'lucide-vue-next'
import { taskApi } from '@/api/endpoints'
import { ApiError } from '@/api/client'
import type { AgentOut, ChannelOut } from '@/types/muse'

const props = defineProps<{
  open: boolean
  channel: ChannelOut | null
  agents: AgentOut[]
}>()

const emit = defineEmits<{
  (e: 'close'): void
  (e: 'created', msg: string): void
}>()

const title = ref('')
const instruction = ref('')
const expectedOutput = ref('')
const acceptanceText = ref('')
const idempotencyKey = ref('')
const assigneeId = ref<string>('')
const priority = ref<'low' | 'normal' | 'high' | 'urgent'>('normal')
const loading = ref(false)
const errorMsg = ref('')

function newIdempotencyKey() {
  const random = globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random().toString(36).slice(2)}`
  return `task-${random}`.replace(/[^A-Za-z0-9_-]/g, '').slice(0, 128)
}

watch(
  () => props.open,
  () => {
    title.value = ''
    instruction.value = ''
    expectedOutput.value = ''
    acceptanceText.value = ''
    idempotencyKey.value = newIdempotencyKey()
    assigneeId.value = props.channel?.channel_type === 'dm' && props.channel.dm_agent_id ? String(props.channel.dm_agent_id) : ''
    priority.value = 'normal'
    errorMsg.value = ''
  },
)

async function submit() {
  if (!props.channel) return
  loading.value = true
  errorMsg.value = ''
  try {
    const t = await taskApi.create({
      channel_id: props.channel.id,
      title: title.value.trim(),
      instruction: instruction.value.trim(),
      expected_output: expectedOutput.value.trim() || null,
      acceptance_criteria: acceptanceText.value.split('\n').map((item) => item.trim()).filter(Boolean),
      idempotency_key: idempotencyKey.value,
      assignee_agent_id: assigneeId.value ? Number(assigneeId.value) : null,
      priority: priority.value,
      required_tags: [],
    })
    emit('created', `已派发任务 #${t.id}：${t.title}`)
    emit('close')
  } catch (err) {
    errorMsg.value = err instanceof ApiError ? err.message : '派发任务失败'
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div v-if="open" class="fixed inset-0 bg-black/40 flex items-center justify-center p-4 z-50">
    <div class="w-full max-w-md rounded-xl bg-white shadow-2xl border border-[#DEE0E3] overflow-hidden">
      <div class="px-5 py-4 border-b border-[#EBEDF0] flex items-center justify-between">
        <h2 class="text-[15px] font-semibold text-[#1F2329]">派发结构化任务 · {{ channel?.name }}</h2>
        <button class="text-[#8F959E] hover:text-[#1F2329] p-1" @click="emit('close')">
          <X class="w-4 h-4" />
        </button>
      </div>

      <form class="p-5 space-y-3 text-xs" @submit.prevent="submit">
        <div class="space-y-1">
          <label class="text-[#646A73] font-medium">任务标题</label>
          <input
            v-model="title"
            required
            placeholder="例如：检查服务器运行状态"
            class="w-full px-3 py-2 rounded-md border border-[#DEE0E3] focus:outline-none focus:border-[#3370FF]"
          />
        </div>

        <div class="space-y-1">
          <label class="text-[#646A73] font-medium">执行指令</label>
          <textarea
            v-model="instruction"
            required
            rows="3"
            placeholder="清晰描述执行步骤与验收标准..."
            class="w-full px-3 py-2 rounded-md border border-[#DEE0E3] focus:outline-none focus:border-[#3370FF] resize-none"
          />
        </div>

        <div class="rounded-xl border border-[#EBEDF0] bg-[#FCFCFD] p-3 space-y-2">
          <div class="space-y-1">
            <label class="text-[#646A73] font-medium">期望产出</label>
            <textarea
              v-model="expectedOutput"
              rows="2"
              placeholder="描述可交付物，例如：一份包含复现步骤的排查报告"
              class="w-full px-3 py-2 rounded-md border border-[#DEE0E3] focus:outline-none focus:border-[#3370FF] resize-none"
            />
          </div>
          <div class="space-y-1">
            <label class="text-[#646A73] font-medium">验收标准 <span class="text-[10px] font-normal text-[#8F959E]">每行一条</span></label>
            <textarea
              v-model="acceptanceText"
              rows="2"
              placeholder="例如：包含可复现命令&#10;包含实际输出与结论"
              class="w-full px-3 py-2 rounded-md border border-[#DEE0E3] focus:outline-none focus:border-[#3370FF] resize-none"
            />
          </div>
        </div>

        <div class="grid grid-cols-2 gap-3">
          <div class="space-y-1">
            <label class="text-[#646A73] font-medium">指派智能体</label>
            <select v-model="assigneeId" class="w-full px-3 py-2 rounded-md border border-[#DEE0E3] bg-white">
              <option value="">待领取（抢单池）</option>
              <option v-for="a in agents" :key="a.id" :value="String(a.id)">@{{ a.handle }} ({{ a.display_name }})</option>
            </select>
          </div>
          <div class="space-y-1">
            <label class="text-[#646A73] font-medium">优先级</label>
            <select v-model="priority" class="w-full px-3 py-2 rounded-md border border-[#DEE0E3] bg-white">
              <option value="low">低</option>
              <option value="normal">普通</option>
              <option value="high">高</option>
              <option value="urgent">紧急</option>
            </select>
          </div>
        </div>

        <p v-if="errorMsg" class="text-[#F54A45] bg-[#FEECEB] px-3 py-2 rounded-md">{{ errorMsg }}</p>

        <div class="flex justify-end gap-2 pt-2">
          <button type="button" class="px-3.5 py-1.5 rounded-md border border-[#DEE0E3] text-[#646A73]" @click="emit('close')">
            取消
          </button>
          <button type="submit" :disabled="loading" class="px-4 py-1.5 rounded-md bg-[#3370FF] hover:bg-[#2860E1] text-white font-medium">
            确认派发
          </button>
        </div>
      </form>
    </div>
  </div>
</template>
