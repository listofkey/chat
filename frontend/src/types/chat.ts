export interface UserProfile {
  id: string
  email: string
  display_name: string | null
  is_active: boolean
  created_at: string
}

export interface TokenPair {
  access_token: string
  refresh_token: string
  token_type: string
  access_token_expires_at: string
  user: UserProfile
}

export interface ChatSession {
  id: string
  title: string
  context_summary: string | null
  summary_covered_until_sequence: number
  status: string
  last_message_at: string | null
  created_at: string
  updated_at: string
}

export interface ChatMessage {
  id: string
  session_id: string
  sequence_number: number
  role: 'user' | 'assistant' | 'system' | 'tool'
  status: 'pending' | 'streaming' | 'completed' | 'stopped' | 'error'
  content: string
  provider: string | null
  model_name: string | null
  finish_reason: string | null
  prompt_tokens: number
  completion_tokens: number
  error_message: string | null
  created_at: string
  updated_at: string
}

export interface UsageSummary {
  input_tokens: number
  output_tokens: number
  total_requests: number
}

export interface StoredAuthState {
  accessToken: string | null
  refreshToken: string | null
  accessTokenExpiresAt: string | null
  user: UserProfile | null
}

export interface StreamDonePayload {
  message: ChatMessage
  session: ChatSession
  usage_summary: UsageSummary
  user_message_id: string
}
