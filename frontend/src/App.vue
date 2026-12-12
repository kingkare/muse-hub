<script setup lang="ts">
import { onMounted } from 'vue'
import { useAuthStore } from '@/stores/auth'
import LoginView from '@/views/LoginView.vue'
import WorkspaceView from '@/views/WorkspaceView.vue'

const auth = useAuthStore()

onMounted(() => {
  auth.restore()
})
</script>

<template>
  <div v-if="!auth.initialized" class="h-screen flex items-center justify-center bg-[#F5F6F7] text-sm text-[#646A73]">
    正在连接 Muse Hub...
  </div>
  <WorkspaceView v-else-if="auth.token && auth.user" />
  <LoginView v-else />
</template>
