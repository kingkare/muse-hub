<script setup lang="ts">
import { computed } from 'vue'
import { Bot, Globe, MessageSquare, Monitor, Sparkles, CheckCircle2, ArrowRight } from 'lucide-vue-next'
import type { AgentOut } from '@/types/muse'

const props = defineProps<{
  agents: AgentOut[]
}>()

const emit = defineEmits<{
  (e: 'addAgent'): void
  (e: 'openVm'): void
  (e: 'goRoles'): void
}>()

const hasAgent = computed(() => props.agents.length > 0)
const hasOnline = computed(() =>
  props.agents.some((a) => !['offline', 'pending_handshake', 'auth_expired'].includes(a.status)),
)
</script>

<template>
  <div class="max-w-2xl mx-auto my-6 sm:my-10 rounded-2xl bg-white border border-[#DCE5FA] shadow-[0_6px_24px_rgba(51,112,255,0.06)] overflow-hidden">
    <div class="px-5 py-4 bg-gradient-to-r from-[#1B2336] via-[#24345C] to-[#3370FF] text-white flex items-center justify-between gap-3">
      <div>
        <div class="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full bg-white/15 text-[11px] font-medium mb-1.5">
          <Sparkles class="w-3 h-3 text-[#93C5FD]" />快速上手 · 3 步组建你的 Muse 军团
        </div>
        <h2 class="text-[16px] font-semibold">欢迎使用 Muse Hub 多智能体工作台</h2>
        <p class="text-xs text-white/80 mt-0.5">支持多账号隔离直连、实时观看并接管 VM 虚拟机、烧录原生 SOUL.md 与手机端操作</p>
      </div>
    </div>

    <div class="p-4 sm:p-5 space-y-3 text-xs">
      <div class="p-3.5 rounded-xl border flex items-start justify-between gap-3" :class="hasAgent ? 'border-[#C6EED3] bg-[#F5FCF7]' : 'border-[#E6E9F0] bg-[#FAFAFB]'">
        <div class="flex items-start gap-2.5 min-w-0">
          <CheckCircle2 v-if="hasAgent" class="w-5 h-5 text-[#2EA121] shrink-0 mt-0.5" />
          <div v-else class="w-5 h-5 rounded-full bg-[#3370FF] text-white text-[11px] font-bold flex items-center justify-center shrink-0 mt-0.5">1</div>
          <div class="space-y-0.5">
            <div class="font-semibold text-[#1F2329] text-[13px]">接入第一个 Meta Muse 成员</div>
            <p class="text-[#646A73] leading-relaxed">点右侧按钮新建成员（推荐「Meta 直连」模式），每个账号自动分配独立隔离目录，互不串号。</p>
          </div>
        </div>
        <button class="px-3 py-1.5 rounded-lg bg-[#3370FF] hover:bg-[#2860E1] text-white font-medium inline-flex items-center gap-1 shrink-0" @click="emit('addAgent')">
          <Bot class="w-3.5 h-3.5" />{{ hasAgent ? '再加成员' : '接入 Muse' }}
        </button>
      </div>

      <div class="p-3.5 rounded-xl border flex items-start justify-between gap-3" :class="hasOnline ? 'border-[#C6EED3] bg-[#F5FCF7]' : 'border-[#E6E9F0] bg-[#FAFAFB]'">
        <div class="flex items-start gap-2.5 min-w-0">
          <CheckCircle2 v-if="hasOnline" class="w-5 h-5 text-[#2EA121] shrink-0 mt-0.5" />
          <div v-else class="w-5 h-5 rounded-full bg-[#3370FF] text-white text-[11px] font-bold flex items-center justify-center shrink-0 mt-0.5">2</div>
          <div class="space-y-0.5">
            <div class="font-semibold text-[#1F2329] text-[13px]">云端浏览器一键免抓包登录 & 赋予角色</div>
            <p class="text-[#646A73] leading-relaxed">在弹窗点「云端登录」完成 Meta 账号登录，系统自动捕获加密 Cookie；还可去角色库一键烧录 VM 原生 <code class="px-1 rounded bg-[#EEF2FF] text-[#3370FF]">SOUL.md</code>。</p>
          </div>
        </div>
        <button class="px-3 py-1.5 rounded-lg border border-[#DCE5FA] bg-white hover:bg-[#EBF2FF] text-[#3370FF] font-medium inline-flex items-center gap-1 shrink-0" @click="emit('goRoles')">
          <Globe class="w-3.5 h-3.5" />逛角色库
        </button>
      </div>

      <div class="p-3.5 rounded-xl border border-[#E6E9F0] bg-[#FAFAFB] flex items-start justify-between gap-3">
        <div class="flex items-start gap-2.5 min-w-0">
          <div class="w-5 h-5 rounded-full bg-[#3370FF] text-white text-[11px] font-bold flex items-center justify-center shrink-0 mt-0.5">3</div>
          <div class="space-y-0.5">
            <div class="font-semibold text-[#1F2329] text-[13px]">直接派活、传图密文或分屏接管 VM</div>
            <p class="text-[#646A73] leading-relaxed">
              在下方输入 <code class="px-1 rounded bg-[#EEF1F7]">@成员</code> 派任务、<code class="px-1 rounded bg-[#EEF1F7]">/</code> 呼出快捷命令、<code class="px-1 rounded bg-[#EEF1F7]">Ctrl+V</code> 粘贴截图、点「密文」阅后即焚发密码，或点顶栏「看 VM」实时分屏接管虚拟机浏览器。
            </p>
          </div>
        </div>
        <button v-if="hasOnline" class="px-3 py-1.5 rounded-lg border border-[#BFD5FF] bg-[#F5F8FF] hover:bg-[#EBF2FF] text-[#245BDB] font-medium inline-flex items-center gap-1 shrink-0" @click="emit('openVm')">
          <Monitor class="w-3.5 h-3.5" />看 VM<ArrowRight class="w-3 h-3" />
        </button>
        <span v-else class="px-2.5 py-1 rounded-md bg-[#F2F3F5] text-[#8F959E] inline-flex items-center gap-1 shrink-0">
          <MessageSquare class="w-3 h-3" />就绪可用
        </span>
      </div>
    </div>
  </div>
</template>
