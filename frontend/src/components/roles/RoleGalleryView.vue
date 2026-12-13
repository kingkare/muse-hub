<script setup lang="ts">
import { computed, ref } from 'vue'
import { Sparkles, Plus, Trash2, Check, X } from 'lucide-vue-next'
import { agentApi, workspaceApi } from '@/api/endpoints'
import { ApiError } from '@/api/client'
import { ROLE_PRESETS, loadCustomRolePresets, saveCustomRolePresets, type RolePreset } from '@/constants/rolePresets'
import type { AgentOut } from '@/types/muse'

const props = defineProps<{ agents: AgentOut[] }>()
const emit = defineEmits<{ (e: 'applied', msg: string): void }>()

const customPresets = ref<RolePreset[]>(loadCustomRolePresets())
const targetByCard = ref<Record<string, number>>({})
const applyingKey = ref('')
const burnSoul = ref(false)
const backupBeforeBurn = ref(true)
const showCreator = ref(false)
const newLabel = ref('')
const newRole = ref('')
const newTagline = ref('')
const newTags = ref('')
const newPrompt = ref('')

const allPresets = computed(() => [...customPresets.value, ...ROLE_PRESETS])

function selectedAgentId(key: string): number {
  return targetByCard.value[key] || props.agents[0]?.id || 0
}

async function applyCardToAgent(preset: RolePreset) {
  const aid = selectedAgentId(preset.key)
  const target = props.agents.find((a) => a.id === aid)
  if (!target) return
  applyingKey.value = preset.key
  try {
    await agentApi.update(target.id, { role: preset.role, system_prompt: preset.prompt })
    let soulMsg = ''
    if (burnSoul.value && target.transport === 'muse_direct') {
      try {
        const res = await workspaceApi.burnPersona(target.id, {
          label: preset.label, role: preset.role, tagline: preset.tagline, prompt: preset.prompt,
          write_team_rules: true, backup_before_burn: backupBeforeBurn.value,
        })
        const bk = res.backups?.length ? `，已备份原文件 ${res.backups.length} 份` : ''
        soulMsg = `（已烧录 VM 原生三件套${bk}）`
      } catch {
        soulMsg = '（本地人设已生效，VM 写入跳过）'
      }
    }
    emit('applied', `已将「${preset.label}」应用到 @${target.handle}（${target.display_name}）${soulMsg}`)
  } catch (err) {
    emit('applied', err instanceof ApiError ? err.message : '应用角色卡失败')
  } finally {
    applyingKey.value = ''
  }
}

function saveCustomCard() {
  if (!newLabel.value.trim() || !newPrompt.value.trim()) return
  const card: RolePreset = {
    key: `custom-${Date.now()}`,
    label: newLabel.value.trim(),
    role: newRole.value.trim() || 'custom',
    defaultName: `${newLabel.value.trim()} Muse`,
    tagline: newTagline.value.trim() || '自定义专属角色模板',
    tags: newTags.value.split(/[,，\s]+/).map((s) => s.trim()).filter(Boolean).slice(0, 4),
    accent: 'from-[#1B2336] to-[#3370FF]',
    prompt: newPrompt.value.trim(),
    custom: true,
  }
  customPresets.value = [card, ...customPresets.value]
  saveCustomRolePresets(customPresets.value)
  newLabel.value = newRole.value = newTagline.value = newTags.value = newPrompt.value = ''
  showCreator.value = false
  emit('applied', `已保存自定义角色卡「${card.label}」`)
}

function deleteCustomCard(key: string) {
  customPresets.value = customPresets.value.filter((c) => c.key !== key)
  saveCustomRolePresets(customPresets.value)
}
</script>

<template>
  <main class="flex-1 min-w-0 flex flex-col bg-[#F7F8FA] overflow-hidden">
    <header class="min-h-[56px] py-2.5 px-3.5 sm:px-6 bg-white border-b border-[#DEE0E3] flex items-center justify-between gap-2.5 flex-wrap shrink-0">
      <div class="min-w-0">
        <h1 class="text-[15px] sm:text-base font-semibold text-[#1F2329] flex items-center gap-1.5">
          <Sparkles class="w-4 h-4 text-[#3370FF] shrink-0" />角色卡模板广场
        </h1>
        <p class="text-[11px] sm:text-xs text-[#8F959E] hidden sm:block">选中目标 Muse 点「直接应用」，无需手动写提示词、立即落库并在下条消息生效</p>
      </div>
      <div class="flex items-center gap-2 shrink-0">
        <label title="不勾选则仅在 Muse Hub 内生效，不改写官方 App 全局 SOUL.md" class="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-[#DEE0E3] bg-[#F8FAFF] text-[11px] text-[#4E5969] cursor-pointer">
          <input v-model="burnSoul" type="checkbox" />同时烧录全局 SOUL.md
        </label>
        <label v-if="burnSoul" title="烧录前把原 SOUL/IDENTITY/AGENTS 自动备份到 VM your_files/backups/" class="inline-flex items-center gap-1 px-2 py-1.5 rounded-lg border border-[#FFD591] bg-[#FFFBE6] text-[11px] text-[#AD4E00] cursor-pointer">
          <input v-model="backupBeforeBurn" type="checkbox" />烧录前备份
        </label>
        <button class="px-3 py-1.5 rounded-lg bg-[#3370FF] hover:bg-[#2860E1] text-white text-xs font-medium inline-flex items-center gap-1 shrink-0" @click="showCreator = !showCreator">
          <X v-if="showCreator" class="w-3.5 h-3.5" /><Plus v-else class="w-3.5 h-3.5" />
          {{ showCreator ? '收起新建' : '新建角色卡' }}
        </button>
      </div>
    </header>

    <div class="flex-1 overflow-y-auto feishu-scroll p-3.5 sm:p-6 space-y-4 sm:space-y-5">
      <!-- 自定义角色卡创建区 -->
      <form v-if="showCreator" class="max-w-3xl p-4 rounded-xl bg-white border border-[#BFD5FF] shadow-sm space-y-3 text-xs" @submit.prevent="saveCustomCard">
        <div class="font-semibold text-[#1F2329]">创建我的专属角色卡模板（保存在浏览器，随时一键套用）</div>
        <div class="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
          <input v-model="newLabel" required placeholder="角色卡名称（如 金融情报官）" class="px-3 py-2 rounded-md border border-[#DEE0E3] focus:outline-none focus:border-[#3370FF]" />
          <input v-model="newRole" placeholder="角色标识（如 finance）" class="px-3 py-2 rounded-md border border-[#DEE0E3] focus:outline-none focus:border-[#3370FF]" />
          <input v-model="newTags" placeholder="能力标签（逗号分隔，如 行情,风控）" class="px-3 py-2 rounded-md border border-[#DEE0E3] focus:outline-none focus:border-[#3370FF]" />
        </div>
        <input v-model="newTagline" placeholder="一句话定位简介" class="w-full px-3 py-2 rounded-md border border-[#DEE0E3] focus:outline-none focus:border-[#3370FF]" />
        <textarea v-model="newPrompt" required rows="3" placeholder="写下该角色的完整人设、输出规范与协作分工提示词..." class="w-full px-3 py-2 rounded-md border border-[#DEE0E3] focus:outline-none focus:border-[#3370FF] resize-none" />
        <div class="flex justify-end"><button type="submit" class="px-4 py-1.5 rounded-md bg-[#3370FF] text-white font-medium">保存角色卡模板</button></div>
      </form>

      <!-- 角色卡画廊 -->
      <div class="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4 max-w-6xl">
        <div v-for="p in allPresets" :key="p.key" class="rounded-xl bg-white border border-[#E4E7EE] overflow-hidden shadow-[0_2px_10px_rgba(0,0,0,0.03)] flex flex-col justify-between">
          <div>
            <div class="px-4 py-3 bg-gradient-to-r text-white flex items-center justify-between gap-2" :class="p.accent">
              <div class="min-w-0">
                <div class="font-semibold text-[14px] flex items-center gap-1.5">
                  <span>{{ p.label }}</span>
                  <span class="px-1.5 py-0.5 rounded bg-white/20 text-[10px] font-mono">{{ p.role }}</span>
                </div>
                <div class="text-[11px] text-white/85 truncate mt-0.5">{{ p.tagline }}</div>
              </div>
              <button v-if="p.custom" title="删除自定义模板" class="p-1 rounded hover:bg-white/20" @click="deleteCustomCard(p.key)"><Trash2 class="w-3.5 h-3.5" /></button>
            </div>
            <div class="p-4 space-y-2.5 text-xs">
              <div class="flex flex-wrap gap-1.5">
                <span v-for="tag in p.tags" :key="tag" class="px-2 py-0.5 rounded-full bg-[#F2F5FF] text-[#3370FF] text-[11px] font-medium">{{ tag }}</span>
              </div>
              <p class="text-[#4E5969] leading-relaxed bg-[#F7F8FA] p-2.5 rounded-lg border border-[#EEF0F4]">{{ p.prompt }}</p>
            </div>
          </div>

          <div class="px-4 py-3 border-t border-[#F0F1F4] flex items-center gap-2 text-xs">
            <select
              :value="selectedAgentId(p.key)"
              class="flex-1 min-w-0 px-2.5 py-1.5 rounded-md border border-[#DEE0E3] bg-white text-[#1F2329]"
              @change="targetByCard[p.key] = Number(($event.target as HTMLSelectElement).value)"
            >
              <option v-if="agents.length === 0" :value="0">暂无成员</option>
              <option v-for="a in agents" :key="a.id" :value="a.id">{{ a.display_name }} (@{{ a.handle }})</option>
            </select>
            <button
              :disabled="agents.length === 0 || applyingKey === p.key"
              class="px-3 py-1.5 rounded-md bg-[#3370FF] hover:bg-[#2860E1] disabled:opacity-50 text-white font-medium shrink-0 inline-flex items-center gap-1"
              @click="applyCardToAgent(p)"
            >
              <Check class="w-3.5 h-3.5" />{{ applyingKey === p.key ? '应用中...' : '直接应用' }}
            </button>
          </div>
        </div>
      </div>
    </div>
  </main>
</template>
