'use client'

import { useState, useRef, useEffect } from 'react'
import { Send, Sparkles, BookOpen, Terminal, AlertCircle, CheckCircle, Loader2 } from 'lucide-react'

// ---------------------------------------------------------------------------
// Shared inline + block markdown renderer (same logic as HelpButton)
// ---------------------------------------------------------------------------
function renderInline(text: string): React.ReactNode[] {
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

function MarkdownContent({ content, isUser }: { content: string; isUser?: boolean }) {
  const lines = content.split('\n')
  const elements: React.ReactNode[] = []
  let i = 0

  while (i < lines.length) {
    const line = lines[i] ?? ''

    // Fenced code block
    if (line.trimStart().startsWith('```')) {
      const codeLines: string[] = []
      i++
      while (i < lines.length && !lines[i]!.trimStart().startsWith('```')) {
        codeLines.push(lines[i]!)
        i++
      }
      elements.push(
        <pre key={i} className="my-2 overflow-x-auto rounded bg-[rgb(8,9,12)] p-3 font-mono text-xs text-[rgb(45,212,191)] leading-relaxed">
          {codeLines.join('\n')}
        </pre>
      )
      i++
      continue
    }

    // Table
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
              <table className="w-full text-sm border-collapse">
                <thead>
                  <tr className="border-b border-[rgb(45,50,65)]">
                    {head.map((cell, ci) => (
                      <th key={ci} className="px-3 py-1.5 text-left font-semibold text-[rgb(45,212,191)]">
                        {renderInline(cell)}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {body.map((row, ri) => (
                    <tr key={ri} className="border-b border-[rgb(35,38,47)]">
                      {row.map((cell, ci) => (
                        <td key={ci} className="px-3 py-1.5 text-[rgb(220,225,237)]">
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
        ? 'text-base font-bold mt-4 mb-1 text-[rgb(232,237,247)]'
        : level === 2
        ? 'text-sm font-bold mt-3 mb-1 text-[rgb(232,237,247)]'
        : 'text-sm font-semibold mt-2 mb-0.5 text-[rgb(200,210,230)]'
      elements.push(<div key={i} className={cls}>{renderInline(text)}</div>)
      i++
      continue
    }

    // Bullet list item
    const bulletMatch = line.match(/^(\s*)([-•*])\s+(.+)/)
    if (bulletMatch) {
      const indent = (bulletMatch[1] ?? '').length
      const bulletText = bulletMatch[3] ?? ''
      elements.push(
        <div key={i} className="flex gap-2" style={{ paddingLeft: `${indent * 4 + 4}px` }}>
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
        <div key={i} className="flex gap-2 pl-1">
          <span className="shrink-0 text-[rgb(154,166,189)] font-mono">{num}.</span>
          <span>{renderInline(numText)}</span>
        </div>
      )
      i++
      continue
    }

    // Blank line
    if (line.trim() === '') {
      elements.push(<div key={i} className="h-2" />)
      i++
      continue
    }

    // Plain text
    elements.push(
      <div key={i} className="leading-relaxed break-words">
        {renderInline(line)}
      </div>
    )
    i++
  }

  return <div className="space-y-0.5 text-sm">{elements}</div>
}

interface Message {
  id: string
  role: 'user' | 'assistant'
  content: string
  timestamp: Date
  safe?: boolean
}

const QUICK_QUESTIONS = [
  "List all CLI commands",
  "How do I scan a repository?",
  "How to fix GitHub token error?",
  "How do I install git hooks on Windows?",
  "Why don't errors show in the dashboard?",
  "How to configure LLM providers?",
  "What security issues can CodeSentry detect?",
  "How do I authenticate with the dashboard?",
]

export default function HelpPage() {
  const [messages, setMessages] = useState<Message[]>([
    {
      id: '1',
      role: 'assistant',
      content: '👋 Hi! I\'m your CodeSentry AI assistant. I can help you with CLI commands, troubleshooting errors, configuration, and more. Ask me anything!',
      timestamp: new Date(),
      safe: true,
    },
  ])
  const [input, setInput] = useState('')
  const [isLoading, setIsLoading] = useState(false)
  const [quickQuestions, setQuickQuestions] = useState<string[]>(QUICK_QUESTIONS)
  const messagesEndRef = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLInputElement>(null)

  useEffect(() => {
    // Fetch quick questions from API
    fetch('/api/help/quick-questions')
      .then(res => res.json())
      .then(data => {
        if (data.questions) {
          setQuickQuestions(data.questions)
        }
      })
      .catch(err => console.error('Failed to load quick questions:', err))
  }, [])

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages])

  const sendMessage = async (question: string) => {
    if (!question.trim()) return

    const userMessage: Message = {
      id: Date.now().toString(),
      role: 'user',
      content: question,
      timestamp: new Date(),
    }

    setMessages(prev => [...prev, userMessage])
    setInput('')
    setIsLoading(true)

    try {
      const response = await fetch('/api/help/ask', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ question }),
      })

      const data = await response.json()

      const assistantMessage: Message = {
        id: (Date.now() + 1).toString(),
        role: 'assistant',
        content: data.response || 'I apologize, but I couldn\'t generate a response. Please try again.',
        timestamp: new Date(),
        safe: data.safe ?? true,
      }

      setMessages(prev => [...prev, assistantMessage])
    } catch (error) {
      const errorMessage: Message = {
        id: (Date.now() + 1).toString(),
        role: 'assistant',
        content: '❌ I encountered an error connecting to the help service. Please check your network connection and try again.',
        timestamp: new Date(),
        safe: true,
      }
      setMessages(prev => [...prev, errorMessage])
    } finally {
      setIsLoading(false)
      inputRef.current?.focus()
    }
  }

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    sendMessage(input)
  }

  const handleQuickQuestion = (question: string) => {
    sendMessage(question)
  }

  return (
    <div className="min-h-screen bg-[rgb(8,9,12)]">
      {/* Header */}
      <header className="border-b border-[rgb(35,38,47)] bg-[rgb(15,17,22)]/90 backdrop-blur-sm sticky top-0 z-10">
        <div className="max-w-5xl mx-auto px-4 py-4 flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-full bg-[rgb(45,212,191)]/10 border border-[rgb(45,212,191)] flex items-center justify-center">
              <Sparkles className="w-5 h-5 text-[rgb(45,212,191)]" />
            </div>
            <div>
              <h1 className="text-xl font-bold text-[rgb(232,237,247)]">CodeSentry AI Help</h1>
              <p className="text-sm text-[rgb(154,166,189)]">Your intelligent assistant</p>
            </div>
          </div>
          <div className="flex gap-2">
            <a
              href="/docs/CLI_GUIDE.md"
              className="flex items-center gap-2 px-3 py-2 text-sm text-[rgb(154,166,189)] hover:bg-[rgb(21,24,31)] hover:text-[rgb(232,237,247)] rounded-lg transition-colors"
            >
              <BookOpen className="w-4 h-4" />
              <span className="hidden sm:inline">Docs</span>
            </a>
            <a
              href="/"
              className="flex items-center gap-2 px-3 py-2 text-sm text-[rgb(154,166,189)] hover:bg-[rgb(21,24,31)] hover:text-[rgb(232,237,247)] rounded-lg transition-colors"
            >
              <Terminal className="w-4 h-4" />
              <span className="hidden sm:inline">Dashboard</span>
            </a>
          </div>
        </div>
      </header>

      <div className="max-w-5xl mx-auto px-4 py-6 flex flex-col h-[calc(100vh-80px)]">
        {/* Quick Questions */}
        {messages.length <= 1 && (
          <div className="mb-6 animate-fade-in">
            <h2 className="text-sm font-semibold text-[rgb(232,237,247)] mb-3">
              Quick Questions
            </h2>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
              {quickQuestions.map((question, idx) => (
                <button
                  key={idx}
                  onClick={() => handleQuickQuestion(question)}
                  className="text-left px-4 py-3 bg-[rgb(15,17,22)] border border-[rgb(35,38,47)] rounded-lg hover:border-[rgb(45,212,191)] hover:shadow-lg hover:shadow-[rgb(45,212,191)]/10 transition-all duration-200 text-sm text-[rgb(232,237,247)] hover:text-[rgb(45,212,191)] group"
                  style={{
                    animationDelay: `${idx * 50}ms`,
                    animation: 'slideUp 0.5s ease-out backwards'
                  }}
                >
                  <span className="group-hover:translate-x-1 inline-block transition-transform">
                    {question}
                  </span>
                </button>
              ))}
            </div>
          </div>
        )}

        {/* Messages */}
        <div className="flex-1 overflow-y-auto mb-4 space-y-4">
          {messages.map((message, idx) => (
            <div
              key={message.id}
              className={`flex ${message.role === 'user' ? 'justify-end' : 'justify-start'} animate-fade-in-up`}
              style={{
                animationDelay: `${idx * 100}ms`
              }}
            >
              <div
                className={`max-w-[80%] rounded-2xl px-4 py-3 ${
                  message.role === 'user'
                    ? 'bg-[rgb(45,212,191)] text-[rgb(8,9,12)] ml-auto'
                    : 'bg-[rgb(15,17,22)] text-[rgb(232,237,247)] border border-[rgb(35,38,47)] shadow-sm'
                }`}
              >
                {message.role === 'assistant' && (
                  <div className="flex items-center gap-2 mb-2 pb-2 border-b border-[rgb(35,38,47)]">
                    <div className="w-6 h-6 rounded-full bg-[rgb(45,212,191)]/10 border border-[rgb(45,212,191)] flex items-center justify-center">
                      <Sparkles className="w-3 h-3 text-[rgb(45,212,191)]" />
                    </div>
                    <span className="text-xs font-semibold text-[rgb(154,166,189)]">
                      AI Assistant
                    </span>
                    {message.safe && (
                      <CheckCircle className="w-4 h-4 text-[rgb(45,212,191)] ml-auto" />
                    )}
                  </div>
                )}
                <div className="prose prose-sm dark:prose-invert max-w-none">
                  {message.role === 'user' ? (
                    <p className="whitespace-pre-wrap break-words">{message.content}</p>
                  ) : (
                    <MarkdownContent content={message.content} />
                  )}
                </div>
                <div className="text-xs text-[rgb(107,118,137)] mt-2">
                  {message.timestamp.toLocaleTimeString()}
                </div>
              </div>
            </div>
          ))}

          {isLoading && (
            <div className="flex justify-start animate-fade-in">
              <div className="max-w-[80%] rounded-2xl px-4 py-3 bg-[rgb(15,17,22)] border border-[rgb(35,38,47)] shadow-sm">
                <div className="flex items-center gap-2">
                  <Loader2 className="w-4 h-4 animate-spin text-[rgb(45,212,191)]" />
                  <span className="text-sm text-[rgb(154,166,189)]">Thinking...</span>
                </div>
              </div>
            </div>
          )}

          <div ref={messagesEndRef} />
        </div>

        {/* Input */}
        <div className="border-t border-[rgb(35,38,47)] pt-4 bg-[rgb(15,17,22)]/90 backdrop-blur-sm">
          <form onSubmit={handleSubmit} className="flex gap-2">
            <input
              ref={inputRef}
              type="text"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder="Ask me anything about CodeSentry..."
              className="flex-1 px-4 py-3 border border-[rgb(35,38,47)] rounded-xl focus:outline-none focus:ring-2 focus:ring-[rgb(45,212,191)]/20 focus:border-[rgb(45,212,191)] bg-[rgb(8,9,12)] text-[rgb(232,237,247)] placeholder-[rgb(107,118,137)]"
              disabled={isLoading}
              maxLength={1000}
            />
            <button
              type="submit"
              disabled={!input.trim() || isLoading}
              className="px-6 py-3 bg-[rgb(45,212,191)] text-[rgb(8,9,12)] rounded-xl hover:bg-[rgb(13,148,136)] disabled:bg-[rgb(35,38,47)] disabled:text-[rgb(107,118,137)] disabled:cursor-not-allowed transition-colors flex items-center gap-2 font-medium shadow-lg hover:shadow-xl hover:shadow-[rgb(45,212,191)]/20"
            >
              <Send className="w-4 h-4" />
              <span className="hidden sm:inline">Send</span>
            </button>
          </form>
          <div className="flex items-center gap-2 mt-2 text-xs text-[rgb(107,118,137)]">
            <AlertCircle className="w-3 h-3" />
            <span>Protected against prompt injection. Only CodeSentry-related questions.</span>
          </div>
        </div>
      </div>

      <style jsx>{`
        @keyframes fade-in {
          from {
            opacity: 0;
          }
          to {
            opacity: 1;
          }
        }

        @keyframes fade-in-up {
          from {
            opacity: 0;
            transform: translateY(10px);
          }
          to {
            opacity: 1;
            transform: translateY(0);
          }
        }

        @keyframes slideUp {
          from {
            opacity: 0;
            transform: translateY(20px);
          }
          to {
            opacity: 1;
            transform: translateY(0);
          }
        }

        .animate-fade-in {
          animation: fade-in 0.5s ease-out;
        }

        .animate-fade-in-up {
          animation: fade-in-up 0.5s ease-out backwards;
        }
      `}</style>
    </div>
  )
}
