'use client'

import { useState } from 'react'
import { Sparkles, X, Send, Loader2, HelpCircle } from 'lucide-react'

interface Message {
  role: 'user' | 'assistant'
  content: string
}

const QUICK_QUESTIONS = [
  'List all CLI commands',
  'How do I scan a repository?',
  'Fix GitHub token error',
  'Install git hooks on Windows',
  'Why no errors in dashboard?',
]

export function HelpButton() {
  const [isOpen, setIsOpen] = useState(false)
  const [messages, setMessages] = useState<Message[]>([])
  const [input, setInput] = useState('')
  const [loading, setLoading] = useState(false)

  const sendMessage = async (question: string) => {
    if (!question.trim()) return

    const userMsg: Message = { role: 'user', content: question }
    setMessages((prev) => [...prev, userMsg])
    setInput('')
    setLoading(true)

    try {
      const res = await fetch('/api/help/ask', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ question }),
      })
      
      if (!res.ok) {
        const errorData = await res.json().catch(() => ({}))
        throw new Error(errorData.error || `HTTP ${res.status}`)
      }
      
      const data = await res.json()

      const assistantMsg: Message = {
        role: 'assistant',
        content: data.response || 'Sorry, I couldn\'t generate a response.',
      }
      setMessages((prev) => [...prev, assistantMsg])
    } catch (error) {
      const errorMessage = error instanceof Error ? error.message : 'Unknown error'
      const fallbackMsg = errorMessage.includes('API') || errorMessage.includes('key')
        ? '⚙️ AI help is not configured. Please set GEMINI_API_KEY in your environment. Check CLI_GUIDE.md for documentation.'
        : '❌ Connection error. Please check your network connection and try again.'
        
      setMessages((prev) => [
        ...prev,
        { role: 'assistant', content: fallbackMsg },
      ])
    } finally {
      setLoading(false)
    }
  }

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    sendMessage(input)
  }

  if (!isOpen) {
    return (
      <button
        onClick={() => setIsOpen(true)}
        className="fixed bottom-6 right-6 z-50 flex h-14 w-14 items-center justify-center rounded-full bg-[rgb(8,9,12)] border border-[rgb(45,212,191)] text-[rgb(45,212,191)] shadow-2xl transition-all hover:scale-110 hover:shadow-[0_0_20px_rgba(45,212,191,0.4)] hover:bg-[rgb(15,17,22)]"
        aria-label="Open help assistant"
      >
        <HelpCircle className="h-6 w-6" />
      </button>
    )
  }

  return (
    <div className="fixed bottom-6 right-6 z-50 flex h-[600px] w-[400px] flex-col rounded-2xl border border-[rgb(35,38,47)] bg-[rgb(15,17,22)] shadow-2xl backdrop-blur-xl">
      {/* Header */}
      <div className="flex items-center justify-between rounded-t-2xl bg-[rgb(21,24,31)] border-b border-[rgb(35,38,47)] p-4">
        <div className="flex items-center gap-2">
          <div className="flex h-8 w-8 items-center justify-center rounded-full bg-[rgb(45,212,191)]/10">
            <Sparkles className="h-4 w-4 text-[rgb(45,212,191)]" />
          </div>
          <div>
            <h3 className="font-semibold text-[rgb(232,237,247)]">AI Help</h3>
            <p className="text-xs text-[rgb(154,166,189)]">Ask me anything</p>
          </div>
        </div>
        <button
          onClick={() => setIsOpen(false)}
          className="rounded-full p-1 transition-colors hover:bg-[rgb(28,32,41)] text-[rgb(154,166,189)] hover:text-[rgb(232,237,247)]"
        >
          <X className="h-5 w-5" />
        </button>
      </div>

      {/* Messages */}
      <div className="flex-1 overflow-y-auto p-4 space-y-3 bg-[rgb(8,9,12)]">
        {messages.length === 0 && (
          <div className="space-y-2">
            <p className="text-sm text-[rgb(154,166,189)] mb-3">
              Quick questions:
            </p>
            {QUICK_QUESTIONS.map((q, i) => (
              <button
                key={i}
                onClick={() => sendMessage(q)}
                className="block w-full rounded-lg border border-[rgb(35,38,47)] bg-[rgb(15,17,22)] p-2 text-left text-xs text-[rgb(232,237,247)] transition-all hover:border-[rgb(45,212,191)] hover:bg-[rgb(21,24,31)]"
              >
                {q}
              </button>
            ))}
          </div>
        )}

        {messages.map((msg, i) => (
          <div
            key={i}
            className={`flex ${msg.role === 'user' ? 'justify-end' : 'justify-start'}`}
          >
            <div
              className={`max-w-[85%] rounded-lg px-3 py-2 text-sm ${
                msg.role === 'user'
                  ? 'bg-[rgb(45,212,191)] text-[rgb(8,9,12)]'
                  : 'border border-[rgb(35,38,47)] bg-[rgb(21,24,31)] text-[rgb(232,237,247)]'
              }`}
            >
              {msg.content.split('\n').map((line, j) => (
                <div key={j} className="whitespace-pre-wrap break-words">
                  {line}
                </div>
              ))}
            </div>
          </div>
        ))}

        {loading && (
          <div className="flex items-center gap-2 text-sm text-[rgb(154,166,189)]">
            <Loader2 className="h-4 w-4 animate-spin text-[rgb(45,212,191)]" />
            <span>Thinking...</span>
          </div>
        )}
      </div>

      {/* Input */}
      <form onSubmit={handleSubmit} className="border-t border-[rgb(35,38,47)] bg-[rgb(15,17,22)] p-3">
        <div className="flex gap-2">
          <input
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Ask about CodeSentry..."
            className="flex-1 rounded-lg border border-[rgb(35,38,47)] bg-[rgb(8,9,12)] px-3 py-2 text-sm text-[rgb(232,237,247)] placeholder-[rgb(107,118,137)] focus:border-[rgb(45,212,191)] focus:outline-none focus:ring-2 focus:ring-[rgb(45,212,191)]/20"
            disabled={loading}
            maxLength={500}
          />
          <button
            type="submit"
            disabled={!input.trim() || loading}
            className="flex items-center justify-center rounded-lg bg-[rgb(45,212,191)] px-4 text-[rgb(8,9,12)] transition-colors hover:bg-[rgb(13,148,136)] disabled:bg-[rgb(35,38,47)] disabled:cursor-not-allowed disabled:text-[rgb(107,118,137)]"
          >
            <Send className="h-4 w-4" />
          </button>
        </div>
        <p className="mt-2 text-xs text-[rgb(107,118,137)]">
          Protected against prompt injection
        </p>
      </form>
    </div>
  )
}
