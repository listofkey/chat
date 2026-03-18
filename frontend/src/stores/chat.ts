import { computed, ref } from 'vue'
import { defineStore } from 'pinia'

import { apiRequest, streamRequest } from '@/api/client'
import type { ChatMessage, ChatSession, StreamDonePayload, UsageSummary } from '@/types/chat'
import { createLocalId } from '@/utils/id'

function compareByUpdatedAt(a: ChatSession, b: ChatSession) {
  return new Date(b.updated_at).getTime() - new Date(a.updated_at).getTime()
}

let _tempSeq = Date.now()

function createTempMessage(sessionId: string, role: ChatMessage['role'], content = ''): ChatMessage {
  const now = new Date().toISOString()
  _tempSeq += 1
  return {
    id: `temp-${createLocalId()}`,
    session_id: sessionId,
    sequence_number: _tempSeq,
    role,
    status: role === 'assistant' ? 'streaming' : 'completed',
    content,
    provider: null,
    model_name: null,
    finish_reason: null,
    prompt_tokens: 0,
    completion_tokens: 0,
    error_message: null,
    created_at: now,
    updated_at: now,
  }
}

export const useChatStore = defineStore('chat', () => {
  const sessions = ref<ChatSession[]>([])
  const messagesBySession = ref<Record<string, ChatMessage[]>>({})
  const activeSessionId = ref<string | null>(null)
  const usageSummary = ref<UsageSummary>({
    input_tokens: 0,
    output_tokens: 0,
    total_requests: 0,
  })
  const loadingSessions = ref(false)
  const loadingMessages = ref(false)
  const sending = ref(false)
  const initializing = ref(false)
  const currentAbortController = ref<AbortController | null>(null)
  const currentStreamingSessionId = ref<string | null>(null)

  const activeSession = computed(() =>
    sessions.value.find((item) => item.id === activeSessionId.value) || null,
  )
  const activeMessages = computed(() =>
    activeSessionId.value ? messagesBySession.value[activeSessionId.value] || [] : [],
  )

  function reset() {
    sessions.value = []
    messagesBySession.value = {}
    activeSessionId.value = null
    usageSummary.value = {
      input_tokens: 0,
      output_tokens: 0,
      total_requests: 0,
    }
    sending.value = false
    initializing.value = false
    currentAbortController.value = null
    currentStreamingSessionId.value = null
  }

  function upsertSession(session: ChatSession) {
    const index = sessions.value.findIndex((item) => item.id === session.id)
    if (index === -1) {
      sessions.value.unshift(session)
    } else {
      sessions.value[index] = session
    }

    sessions.value.sort(compareByUpdatedAt)
  }

  function replaceMessage(sessionId: string, tempId: string, nextMessage: ChatMessage) {
    const list = messagesBySession.value[sessionId] || []
    const index = list.findIndex((item) => item.id === tempId)
    if (index === -1) {
      list.push(nextMessage)
    } else {
      list[index] = nextMessage
    }
    messagesBySession.value[sessionId] = [...list]
  }

  function appendOrReplaceMessage(sessionId: string, message: ChatMessage) {
    const list = messagesBySession.value[sessionId] || []
    const index = list.findIndex((item) => item.id === message.id)
    if (index === -1) {
      list.push(message)
    } else {
      list[index] = message
    }
    list.sort((a, b) => a.sequence_number - b.sequence_number)
    messagesBySession.value[sessionId] = [...list]
  }

  async function loadSessions() {
    loadingSessions.value = true
    try {
      const payload = await apiRequest<ChatSession[]>('/chat/sessions')
      sessions.value = [...payload].sort(compareByUpdatedAt)
      const [firstSession] = sessions.value
      if (!activeSessionId.value && firstSession) {
        activeSessionId.value = firstSession.id
      }
    } finally {
      loadingSessions.value = false
    }
  }

  async function loadMessages(sessionId: string) {
    loadingMessages.value = true
    try {
      const payload = await apiRequest<ChatMessage[]>(`/chat/sessions/${sessionId}/messages`)
      messagesBySession.value[sessionId] = payload
    } finally {
      loadingMessages.value = false
    }
  }

  async function loadUsageSummary() {
    usageSummary.value = await apiRequest<UsageSummary>('/chat/usage/summary')
  }

  async function initialize() {
    if (initializing.value) {
      return
    }

    initializing.value = true
    try {
      await Promise.all([loadSessions(), loadUsageSummary()])
      if (sessions.value.length === 0) {
        const session = await createSession()
        activeSessionId.value = session.id
      }
      if (activeSessionId.value) {
        await loadMessages(activeSessionId.value)
      }
    } finally {
      initializing.value = false
    }
  }

  async function createSession(title?: string) {
    const payload = await apiRequest<ChatSession>('/chat/sessions', {
      method: 'POST',
      body: JSON.stringify({ title }),
    })
    upsertSession(payload)
    messagesBySession.value[payload.id] = []
    activeSessionId.value = payload.id
    return payload
  }

  async function selectSession(sessionId: string) {
    activeSessionId.value = sessionId
    if (!messagesBySession.value[sessionId]) {
      await loadMessages(sessionId)
    }
  }

  async function renameSession(sessionId: string, title: string) {
    const payload = await apiRequest<ChatSession>(`/chat/sessions/${sessionId}`, {
      method: 'PATCH',
      body: JSON.stringify({ title }),
    })
    upsertSession(payload)
  }

  async function deleteSession(sessionId: string) {
    await apiRequest(`/chat/sessions/${sessionId}`, { method: 'DELETE' })
    sessions.value = sessions.value.filter((item) => item.id !== sessionId)
    delete messagesBySession.value[sessionId]

    if (activeSessionId.value === sessionId) {
      const fallback = sessions.value[0]
      if (fallback) {
        activeSessionId.value = fallback.id
        await loadMessages(fallback.id)
      } else {
        const session = await createSession()
        await loadMessages(session.id)
      }
    }
  }

  async function sendMessage(content: string) {
    const trimmed = content.trim()
    if (!trimmed || sending.value) {
      return
    }

    let sessionId = activeSessionId.value
    if (!sessionId) {
      const session = await createSession()
      sessionId = session.id
    }

    const userTempMessage = createTempMessage(sessionId, 'user', trimmed)
    const assistantTempMessage = createTempMessage(sessionId, 'assistant')
    let assistantMessageId = assistantTempMessage.id
    let aborted = false

    appendOrReplaceMessage(sessionId, userTempMessage)
    appendOrReplaceMessage(sessionId, assistantTempMessage)

    sending.value = true
    currentStreamingSessionId.value = sessionId
    const controller = new AbortController()
    currentAbortController.value = controller

    try {
      await streamRequest(`/chat/sessions/${sessionId}/messages/stream`, { content: trimmed }, {
        signal: controller.signal,
        onEvent: (event, data) => {
          if (event === 'assistant_message') {
            const nextId = data.assistant_message_id as string
            replaceMessage(sessionId, assistantMessageId, { ...assistantTempMessage, id: nextId })
            assistantMessageId = nextId
            assistantTempMessage.id = nextId
            return
          }

          if (event === 'delta') {
            assistantTempMessage.content += data.content
            assistantTempMessage.updated_at = new Date().toISOString()
            replaceMessage(sessionId, assistantMessageId, { ...assistantTempMessage, id: assistantMessageId })
            return
          }

          if (event === 'done') {
            const payload = data as StreamDonePayload
            replaceMessage(sessionId, assistantMessageId, payload.message)
            upsertSession(payload.session)
            usageSummary.value = payload.usage_summary
          }

          if (event === 'error') {
            assistantTempMessage.status = 'error'
            assistantTempMessage.error_message = data.message
            replaceMessage(sessionId, assistantMessageId, { ...assistantTempMessage, id: assistantMessageId })
            throw new Error(data.message)
          }
        },
      })
    } catch (error) {
      if (error instanceof DOMException && error.name === 'AbortError') {
        aborted = true
      } else {
        throw error
      }
    } finally {
      sending.value = false
      currentAbortController.value = null
      currentStreamingSessionId.value = null
      await loadSessions()
      if (sessionId && !aborted) {
        await loadMessages(sessionId)
      }
      await loadUsageSummary()
    }
  }

  async function stopStreaming() {
    const sessionId = currentStreamingSessionId.value
    const controller = currentAbortController.value
    if (!sessionId || !controller) {
      return
    }

    controller.abort()
    currentAbortController.value = null
    currentStreamingSessionId.value = null
    sending.value = false

    const list = messagesBySession.value[sessionId] || []
    const target = [...list].reverse().find((item) => item.role === 'assistant' && item.status === 'streaming')
    if (target) {
      target.status = 'stopped'
      target.finish_reason = 'stopped'
      target.updated_at = new Date().toISOString()
      appendOrReplaceMessage(sessionId, { ...target })
    }

    try {
      await apiRequest(`/chat/sessions/${sessionId}/stop`, { method: 'POST' })
    } catch {
      // Best effort. The fetch abort already stops the browser side stream.
    }

    await Promise.all([loadSessions(), loadMessages(sessionId), loadUsageSummary()])
  }

  return {
    sessions,
    messagesBySession,
    activeSessionId,
    activeSession,
    activeMessages,
    usageSummary,
    loadingSessions,
    loadingMessages,
    sending,
    initializing,
    currentStreamingSessionId,
    reset,
    initialize,
    loadSessions,
    loadMessages,
    loadUsageSummary,
    createSession,
    selectSession,
    renameSession,
    deleteSession,
    sendMessage,
    stopStreaming,
  }
})
