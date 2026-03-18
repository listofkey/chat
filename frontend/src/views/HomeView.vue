<script setup lang="ts">
import { computed, nextTick, onMounted, reactive, ref, watch } from 'vue'
import { Delete, EditPen, Plus, SwitchButton, VideoPause } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'

import MarkdownRenderer from '@/components/MarkdownRenderer.vue'
import { useAuthStore } from '@/stores/auth'
import { useChatStore } from '@/stores/chat'
import type { ChatSession } from '@/types/chat'

const authStore = useAuthStore()
const chatStore = useChatStore()

const authMode = ref<'login' | 'register'>('login')
const authLoading = ref(false)
const composer = ref('')
const messagesPanelRef = ref<HTMLElement | null>(null)

const authForm = reactive({
  email: '',
  password: '',
  display_name: '',
})

const usageCards = computed(() => [
  { label: '输入 Token', value: chatStore.usageSummary.input_tokens.toLocaleString() },
  { label: '输出 Token', value: chatStore.usageSummary.output_tokens.toLocaleString() },
  { label: '请求次数', value: chatStore.usageSummary.total_requests.toLocaleString() },
])

function formatSessionTime(value: string | null) {
  if (!value) {
    return '刚创建'
  }

  return new Intl.DateTimeFormat('zh-CN', {
    month: 'numeric',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  }).format(new Date(value))
}

function roleLabel(role: string) {
  if (role === 'user') return '你'
  if (role === 'assistant') return '助手'
  return role
}

function statusLabel(status: string) {
  const map: Record<string, string> = {
    pending: '等待中',
    streaming: '生成中',
    completed: '已完成',
    stopped: '已停止',
    error: '出错',
  }
  return map[status] || status
}

async function scrollToBottom(force = false) {
  await nextTick()
  const container = messagesPanelRef.value
  if (!container) {
    return
  }

  if (force) {
    container.scrollTop = container.scrollHeight
    return
  }

  const nearBottom = container.scrollHeight - container.scrollTop - container.clientHeight < 160
  if (nearBottom) {
    container.scrollTop = container.scrollHeight
  }
}

async function bootstrapWorkspace() {
  try {
    await authStore.fetchMe()
    await chatStore.initialize()
    await scrollToBottom(true)
  } catch (error) {
    console.error(error)
    chatStore.reset()
    await authStore.logout()
  }
}

async function submitAuth() {
  authLoading.value = true
  try {
    if (authMode.value === 'login') {
      await authStore.login({
        email: authForm.email,
        password: authForm.password,
      })
    } else {
      await authStore.register({
        email: authForm.email,
        password: authForm.password,
        display_name: authForm.display_name,
      })
    }

    await chatStore.initialize()
    authForm.password = ''
    await scrollToBottom(true)
    ElMessage.success(authMode.value === 'login' ? '登录成功' : '注册成功')
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '请求失败')
  } finally {
    authLoading.value = false
  }
}

async function handleLogout() {
  try {
    if (chatStore.sending) {
      await chatStore.stopStreaming()
    }
    chatStore.reset()
    await authStore.logout()
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '退出失败')
  }
}

async function handleCreateSession() {
  try {
    const session = await chatStore.createSession()
    await chatStore.loadMessages(session.id)
    await scrollToBottom(true)
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '创建会话失败')
  }
}

async function handleSelectSession(sessionId: string) {
  try {
    await chatStore.selectSession(sessionId)
    await scrollToBottom(true)
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '加载会话失败')
  }
}

async function handleRenameSession(session: ChatSession) {
  try {
    const { value } = await ElMessageBox.prompt('输入新的会话名称', '重命名对话', {
      inputValue: session.title,
      inputPattern: /\S+/,
      inputErrorMessage: '名称不能为空',
    })
    await chatStore.renameSession(session.id, value)
    ElMessage.success('已更新会话名称')
  } catch (error) {
    if (error === 'cancel' || error === 'close') {
      return
    }
    ElMessage.error(error instanceof Error ? error.message : '重命名失败')
  }
}

async function handleDeleteSession(session: ChatSession) {
  try {
    await ElMessageBox.confirm(`确定删除「${session.title}」吗？`, '删除对话', {
      confirmButtonText: '删除',
      cancelButtonText: '取消',
      type: 'warning',
    })
    await chatStore.deleteSession(session.id)
    ElMessage.success('会话已删除')
  } catch (error) {
    if (error === 'cancel' || error === 'close') {
      return
    }
    ElMessage.error(error instanceof Error ? error.message : '删除失败')
  }
}

async function handleSendMessage() {
  const payload = composer.value.trim()
  if (!payload) {
    return
  }

  composer.value = ''
  try {
    await chatStore.sendMessage(payload)
    await scrollToBottom(true)
  } catch (error) {
    composer.value = payload
    ElMessage.error(error instanceof Error ? error.message : '发送失败')
  }
}

async function handleStopMessage() {
  try {
    await chatStore.stopStreaming()
    ElMessage.info('已停止生成')
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '停止失败')
  }
}

function handleComposerKeydown(event: KeyboardEvent) {
  if (event.key === 'Enter' && !event.shiftKey) {
    event.preventDefault()
    void handleSendMessage()
  }
}

watch(
  () => chatStore.activeMessages.map((item) => `${item.id}:${item.content.length}:${item.status}`).join('|'),
  async () => {
    await scrollToBottom(true)
  },
)

watch(
  () => authStore.isAuthenticated,
  (isAuthenticated) => {
    if (!isAuthenticated) {
      chatStore.reset()
    }
  },
)

onMounted(async () => {
  if (authStore.isAuthenticated) {
    await bootstrapWorkspace()
  }
})
</script>

<template>
  <div class="workspace-shell">
    <div class="orb orb-a" />
    <div class="orb orb-b" />

    <section v-if="!authStore.isAuthenticated" class="auth-screen">
      <div class="auth-copy">
        <p class="eyebrow">JianChat</p>
        <h1>个人问答项目</h1>
        <p class="lead">
          支持多会话、上下文记忆、SSE 流式输出、Markdown 渲染和 Anthropic 接入。未配置 API Key 时，会自动降级到本地演示模式。
        </p>
        <div class="feature-grid">
          <article>
            <span>01</span>
            <strong>会话隔离</strong>
            <p>每个用户独立保存对话历史和 Token 统计。</p>
          </article>
          <article>
            <span>02</span>
            <strong>流式回复</strong>
            <p>逐段显示模型输出，并支持客户端停止生成。</p>
          </article>
          <article>
            <span>03</span>
            <strong>Markdown 支持</strong>
            <p>渲染代码块、表格和数学公式，适合技术问答。</p>
          </article>
        </div>
      </div>

      <div class="auth-panel">
        <div class="auth-tabs">
          <button :class="{ active: authMode === 'login' }" @click="authMode = 'login'">登录</button>
          <button :class="{ active: authMode === 'register' }" @click="authMode = 'register'">注册</button>
        </div>

        <el-form label-position="top" @submit.prevent="submitAuth">
          <el-form-item label="邮箱">
            <el-input v-model="authForm.email" placeholder="name@example.com" />
          </el-form-item>
          <el-form-item v-if="authMode === 'register'" label="昵称">
            <el-input v-model="authForm.display_name" placeholder="可选，默认使用邮箱前缀" />
          </el-form-item>
          <el-form-item label="密码">
            <el-input v-model="authForm.password" type="password" show-password placeholder="至少 6 位" />
          </el-form-item>
          <el-button class="auth-submit" type="primary" :loading="authLoading" @click="submitAuth">
            {{ authMode === 'login' ? '进入工作台' : '创建账户' }}
          </el-button>
        </el-form>
      </div>
    </section>

    <section v-else class="chat-screen">
      <aside class="sidebar">
        <div class="brand-panel">
          <p class="eyebrow">JianChat</p>
          <h2>{{ authStore.displayName }}</h2>
          <p class="brand-meta">{{ authStore.user?.email }}</p>
        </div>

        <div class="usage-grid">
          <article v-for="card in usageCards" :key="card.label">
            <span>{{ card.label }}</span>
            <strong>{{ card.value }}</strong>
          </article>
        </div>

        <div class="sidebar-actions">
          <el-button class="fill-button" :icon="Plus" @click="handleCreateSession">新建对话</el-button>
          <el-button text :icon="SwitchButton" @click="handleLogout">退出登录</el-button>
        </div>

        <div class="session-list">
          <button
            v-for="session in chatStore.sessions"
            :key="session.id"
            class="session-card"
            :class="{ active: session.id === chatStore.activeSessionId }"
            @click="handleSelectSession(session.id)"
          >
            <div class="session-main">
              <strong>{{ session.title }}</strong>
              <span>{{ formatSessionTime(session.last_message_at || session.updated_at) }}</span>
            </div>
            <div class="session-actions">
              <el-button text :icon="EditPen" @click.stop="handleRenameSession(session)" />
              <el-button text :icon="Delete" @click.stop="handleDeleteSession(session)" />
            </div>
          </button>
        </div>
      </aside>

      <main class="chat-panel">
        <header class="chat-header">
          <div>
            <p class="eyebrow">当前会话</p>
            <h2>{{ chatStore.activeSession?.title || '准备开始新对话' }}</h2>
          </div>
          <div class="header-state">
            <span class="status-pill">{{ chatStore.sending ? '生成中' : '已就绪' }}</span>
            <span class="status-pill subtle">
              {{ chatStore.activeMessages.length }} 条消息
            </span>
          </div>
        </header>

        <section ref="messagesPanelRef" class="messages-panel">
          <div v-if="chatStore.loadingMessages" class="empty-state">
            <p>正在加载消息…</p>
          </div>

          <div v-else-if="chatStore.activeMessages.length === 0" class="empty-state">
            <p>从右下角输入框开始你的第一个问题。</p>
            <span>支持多轮上下文问答和流式响应。</span>
          </div>

          <article
            v-for="message in chatStore.activeMessages"
            :key="message.id"
            class="message-card"
            :class="message.role"
          >
            <div class="message-topline">
              <div>
                <strong>{{ roleLabel(message.role) }}</strong>
                <span>{{ statusLabel(message.status) }}</span>
              </div>
              <small>{{ formatSessionTime(message.created_at) }}</small>
            </div>
            <MarkdownRenderer :content="message.content || (message.status === 'streaming' ? '正在生成…' : '')" />
          </article>
        </section>

        <footer class="composer-panel">
          <el-input
            v-model="composer"
            class="composer-input"
            type="textarea"
            resize="none"
            :autosize="{ minRows: 3, maxRows: 8 }"
            placeholder="输入你的问题，Enter 发送，Shift+Enter 换行"
            @keydown="handleComposerKeydown"
          />

          <div class="composer-bottom">
            <div class="composer-hint">
              <span v-if="chatStore.activeSession?.context_summary">已启用会话摘要压缩</span>
              <span v-else>当前使用短期上下文窗口</span>
            </div>

            <div class="composer-actions">
              <el-button
                v-if="chatStore.sending"
                type="warning"
                plain
                :icon="VideoPause"
                @click="handleStopMessage"
              >
                停止生成
              </el-button>
              <el-button class="send-button" type="primary" :disabled="chatStore.sending" @click="handleSendMessage">
                发送问题
              </el-button>
            </div>
          </div>
        </footer>
      </main>
    </section>
  </div>
</template>

<style scoped>
.workspace-shell {
  position: relative;
  min-height: 100vh;
  overflow: hidden;
  padding: 24px;
}

.orb {
  position: absolute;
  border-radius: 999px;
  filter: blur(80px);
  opacity: 0.6;
  pointer-events: none;
}

.orb-a {
  top: -120px;
  left: -80px;
  width: 320px;
  height: 320px;
  background: rgba(34, 211, 238, 0.16);
}

.orb-b {
  right: -120px;
  bottom: -120px;
  width: 360px;
  height: 360px;
  background: rgba(251, 191, 36, 0.12);
}

.auth-screen,
.chat-screen {
  position: relative;
  z-index: 1;
}

.auth-screen {
  display: grid;
  grid-template-columns: minmax(0, 1.2fr) minmax(320px, 420px);
  gap: 24px;
  align-items: stretch;
  min-height: calc(100vh - 48px);
}

.auth-copy,
.auth-panel,
.sidebar,
.chat-panel {
  backdrop-filter: blur(18px);
  background: rgba(7, 14, 24, 0.72);
  border: 1px solid rgba(148, 163, 184, 0.14);
  border-radius: 28px;
  box-shadow: 0 24px 60px rgba(2, 8, 23, 0.28);
}

.auth-copy {
  padding: 48px;
  display: flex;
  flex-direction: column;
  justify-content: center;
}

.eyebrow {
  font-size: 0.82rem;
  letter-spacing: 0.28em;
  text-transform: uppercase;
  color: #7dd3fc;
  margin-bottom: 12px;
}

.auth-copy h1 {
  font-size: clamp(2.6rem, 5vw, 4.6rem);
  line-height: 0.96;
  margin-bottom: 18px;
}

.lead {
  max-width: 620px;
  color: rgba(226, 232, 240, 0.78);
  font-size: 1.04rem;
}

.feature-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 16px;
  margin-top: 36px;
}

.feature-grid article {
  padding: 18px;
  border-radius: 20px;
  background: rgba(15, 23, 42, 0.46);
  border: 1px solid rgba(148, 163, 184, 0.08);
}

.feature-grid span {
  color: #fbbf24;
  font-size: 0.76rem;
  letter-spacing: 0.2em;
}

.feature-grid strong {
  display: block;
  margin: 12px 0 8px;
  font-size: 1.05rem;
}

.feature-grid p {
  color: rgba(226, 232, 240, 0.72);
  font-size: 0.94rem;
}

.auth-panel {
  padding: 28px;
  align-self: center;
}

.auth-tabs {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 8px;
  margin-bottom: 24px;
}

.auth-tabs button {
  border: 0;
  border-radius: 16px;
  padding: 12px;
  color: rgba(226, 232, 240, 0.7);
  background: rgba(30, 41, 59, 0.56);
  transition: 0.2s ease;
  cursor: pointer;
}

.auth-tabs button.active {
  color: #08111f;
  background: linear-gradient(135deg, #fde68a, #67e8f9);
  font-weight: 700;
}

.auth-submit {
  width: 100%;
  margin-top: 8px;
}

.chat-screen {
  display: grid;
  grid-template-columns: 320px minmax(0, 1fr);
  gap: 20px;
  height: calc(100vh - 48px);
}

.sidebar {
  padding: 20px;
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-height: 0;
}

.brand-panel {
  padding: 20px;
  border-radius: 22px;
  background: linear-gradient(150deg, rgba(14, 165, 233, 0.14), rgba(250, 204, 21, 0.12));
}

.brand-panel h2 {
  margin-bottom: 6px;
}

.brand-meta {
  color: rgba(226, 232, 240, 0.68);
}

.usage-grid {
  display: grid;
  gap: 10px;
}

.usage-grid article {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 14px 16px;
  border-radius: 18px;
  background: rgba(15, 23, 42, 0.56);
}

.usage-grid span {
  color: rgba(226, 232, 240, 0.72);
  font-size: 0.9rem;
}

.usage-grid strong {
  font-size: 1rem;
}

.sidebar-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.fill-button {
  flex: 1;
}

.session-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
  flex: 1;
  min-height: 0;
  overflow: auto;
  padding-right: 4px;
}

.session-card {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 10px;
  width: 100%;
  padding: 14px 16px;
  border: 1px solid transparent;
  border-radius: 18px;
  background: rgba(15, 23, 42, 0.42);
  color: inherit;
  cursor: pointer;
  transition: 0.2s ease;
  text-align: left;
}

.session-card:hover,
.session-card.active {
  border-color: rgba(125, 211, 252, 0.35);
  transform: translateY(-1px);
  background: rgba(15, 23, 42, 0.76);
}

.session-main {
  min-width: 0;
}

.session-main strong,
.session-main span {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.session-main span {
  margin-top: 6px;
  font-size: 0.85rem;
  color: rgba(226, 232, 240, 0.64);
}

.session-actions {
  display: flex;
  align-items: center;
  gap: 2px;
}

.chat-panel {
  display: flex;
  flex-direction: column;
  min-height: 0;
  padding: 22px;
}

.chat-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  padding-bottom: 18px;
}

.header-state {
  display: flex;
  gap: 10px;
  flex-wrap: wrap;
}

.status-pill {
  padding: 8px 12px;
  border-radius: 999px;
  background: rgba(103, 232, 249, 0.14);
  color: #a5f3fc;
  font-size: 0.88rem;
}

.status-pill.subtle {
  background: rgba(148, 163, 184, 0.12);
  color: rgba(226, 232, 240, 0.8);
}

.messages-panel {
  flex: 1;
  overflow: auto;
  display: flex;
  flex-direction: column;
  gap: 14px;
  padding-right: 4px;
}

.empty-state {
  min-height: 240px;
  display: grid;
  place-items: center;
  text-align: center;
  color: rgba(226, 232, 240, 0.66);
  border-radius: 24px;
  background: rgba(15, 23, 42, 0.34);
}

.message-card {
  padding: 18px 20px;
  border-radius: 24px;
  background: rgba(15, 23, 42, 0.52);
  border: 1px solid rgba(148, 163, 184, 0.08);
}

.message-card.user {
  background: linear-gradient(180deg, rgba(14, 165, 233, 0.2), rgba(15, 23, 42, 0.42));
}

.message-card.assistant {
  background: linear-gradient(180deg, rgba(250, 204, 21, 0.08), rgba(15, 23, 42, 0.48));
}

.message-topline {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 14px;
  color: rgba(226, 232, 240, 0.72);
}

.message-topline strong {
  margin-right: 10px;
  color: #f8fafc;
}

.composer-panel {
  margin-top: 18px;
  padding-top: 18px;
  border-top: 1px solid rgba(148, 163, 184, 0.12);
}

.composer-bottom {
  margin-top: 12px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
}

.composer-hint {
  color: rgba(226, 232, 240, 0.64);
  font-size: 0.88rem;
}

.composer-actions {
  display: flex;
  gap: 10px;
}

.send-button {
  min-width: 110px;
}

@media (max-width: 1100px) {
  .auth-screen,
  .chat-screen {
    grid-template-columns: 1fr;
  }

  .feature-grid {
    grid-template-columns: 1fr;
  }

  .sidebar {
    min-height: auto;
  }
}

@media (max-width: 640px) {
  .workspace-shell {
    padding: 12px;
  }

  .auth-copy,
  .auth-panel,
  .sidebar,
  .chat-panel {
    border-radius: 22px;
  }

  .composer-bottom,
  .chat-header,
  .sidebar-actions {
    flex-direction: column;
    align-items: stretch;
  }

  .header-state,
  .composer-actions {
    width: 100%;
  }

  .composer-actions :deep(.el-button) {
    flex: 1;
  }
}
</style>
