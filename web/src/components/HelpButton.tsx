'use client'

import { useState } from 'react'
import { Sparkles, X, Send, Loader2, HelpCircle } from 'lucide-react'

// ---------------------------------------------------------------------------
// Lightweight markdown renderer — handles the subset the AI help bot produces:
//   ## headings, **bold**, `inline code`, fenced code blocks, tables,
//   bullet lists (- / •), numbered lists, and blank-line paragraph breaks.
// ---------------------------------------------------------------------------
function renderInline(text: string): React.ReactNode[] {
  // Split on **bold** and `code` spans
  const parts = text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g)
  return parts.map((part, i) => {
    if (part.startsWith('**') && part.endsWith('**'))
      return <strong key={i} className="font-semibold">{part.slice(2, -2)}</strong>
    if (part.startsWith('`') && part.endsWith('`'))
      return (
        <code key={i} className="rounded bg-[rgb(8,9,12)] px-1 py-0.5 font-mono text-[0.75rem] text-[rgb(45,212,191)]">
          {part.slice(1, -1)}
        </code>
      )
    return part
  })
}

function MarkdownContent({ content }: { content: string }) {
  const lines = content.split('\n')
  const elements: React.ReactNode[] = []
  let i = 0

  while (i < lines.length) {
    const line = lines[i] ?? ''

    // Fenced code block
    if (line.trimStart().startsWith('```')) {
      const lang = line.replace(/^```/, '').trim()
      const codeLines: string[] = []
      i++
      while (i < lines.length && !lines[i]!.trimStart().startsWith('```')) {
        codeLines.push(lines[i]!)
        i++
      }
      elements.push(
        <pre key={i} className="my-2 overflow-x-auto rounded bg-[rgb(8,9,12)] p-2 font-mono text-[0.72rem] text-[rgb(45,212,191)] leading-relaxed">
          {codeLines.join('\n')}
        </pre>
      )
      i++ // skip closing ```
      continue
    }

    // Table (line contains |)
    if (line.includes('|')) {
      const tableLines: string[] = []
      while (i < lines.length && lines[i]!.includes('|')) {
        tableLines.push(lines[i]!)
        i++
      }
      const rows = tableLines.filter(r => !/^\s*\|[-|\s:]+\|\s*$/.test(r))
      const parsed = rows.map(r =>
        r.split('|').map(c => c.trim()).filter((_, ci, arr) => ci > 0 && ci < arr.length - 1)
      )
      if (parsed.length > 0) {
        const [head, ...body] = parsed
        if (head && head.length > 0) {
          elements.push(
            <div key={i} className="my-2 overflow-x-auto">
              <table className="w-full text-xs border-collapse">
                <thead>
                  <tr className="border-b border-[rgb(45,50,65)]">
                    {head.map((cell, ci) => (
                      <th key={ci} className="px-2 py-1 text-left font-semibold text-[rgb(45,212,191)]">
                        {renderInline(cell)}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {body.map((row, ri) => (
                    <tr key={ri} className="border-b border-[rgb(35,38,47)]">
                      {row.map((cell, ci) => (
                        <td key={ci} className="px-2 py-1 text-[rgb(220,225,237)]">
                          {renderInline(cell)}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )
        }
      }
      continue
    }

    // Headings
    const headingMatch = line.match(/^(#{1,3})\s+(.+)/)
    if (headingMatch) {
      const level = (headingMatch[1] ?? '').length
      const text = headingMatch[2] ?? ''
      const cls = level === 1
        ? 'text-sm font-bold mt-3 mb-1 text-[rgb(232,237,247)]'
        : level === 2
        ? 'text-xs font-bold mt-2 mb-1 text-[rgb(232,237,247)]'
        : 'text-xs font-semibold mt-2 mb-0.5 text-[rgb(200,210,230)]'
      elements.push(<div key={i} className={cls}>{renderInline(text)}</div>)
      i++
      continue
    }

    // Bullet list item (- or •)
    const bulletMatch = line.match(/^(\s*)([-•*])\s+(.+)/)
    if (bulletMatch) {
      const indent = (bulletMatch[1] ?? '').length
      const bulletText = bulletMatch[3] ?? ''
      elements.push(
        <div key={i} className="flex gap-1.5" style={{ paddingLeft: `${indent * 4 + 4}px` }}>
          <span className="mt-0.5 shrink-0 text-[rgb(45,212,191)]">•</span>
          <span>{renderInline(bulletText)}</span>
        </div>
      )
      i++
      continue
    }

    // Numbered list item
    const numMatch = line.match(/^(\s*)(\d+)\.\s+(.+)/)
    if (numMatch) {
      const num = numMatch[2] ?? ''
      const numText = numMatch[3] ?? ''
      elements.push(
        <div key={i} className="flex gap-1.5 pl-1">
          <span className="shrink-0 text-[rgb(154,166,189)]">{num}.</span>
          <span>{renderInline(numText)}</span>
        </div>
      )
      i++
      continue
    }

    // Blank line → small gap
    if (line.trim() === '') {
      elements.push(<div key={i} className="h-1.5" />)
      i++
      continue
    }

    // Plain paragraph line
    elements.push(
      <div key={i} className="leading-relaxed break-words">
        {renderInline(line)}
      </div>
    )
    i++
  }

  return <div className="space-y-0.5 text-xs">{elements}</div>
}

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
              {msg.role === 'user' ? (
                <span className="whitespace-pre-wrap break-words">{msg.content}</span>
              ) : (
                <MarkdownContent content={msg.content} />
              )}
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
