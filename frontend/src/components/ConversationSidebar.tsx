import { useEffect, useRef, useState, type ReactNode } from 'react'
import { MoreHorizontal, Pencil, Pin, PinOff, Plus, Search, Trash2, X } from 'lucide-react'
import type { Conversation } from '../lib/api'
import { groupConversations, isConversationSearchShortcut } from '../lib/conversations'
import { Brand } from './Brand'
import { Button, Dialog, IconButton, Input, Popover, Tooltip } from './ui'

interface Props {
  conversations: Conversation[]
  activeId: string | null
  open: boolean
  onOpenChange: (open: boolean) => void
  locked: boolean
  loading: boolean
  error: string | null
  onRetry: () => void
  onNew: () => void
  onSelect: (id: string) => void
  onRename: (id: string, title: string) => Promise<void>
  onDelete: (id: string) => Promise<void>
  onPin: (id: string, pinned: boolean) => Promise<void>
  children: ReactNode
}

function ConversationItem({ conversation, active, locked, onSelect, onAction }: {
  conversation: Conversation
  active: boolean
  locked: boolean
  onSelect: () => void
  onAction: (action: 'rename' | 'delete' | 'pin') => void
}) {
  const [menuOpen, setMenuOpen] = useState(false)
  return (
    <div className="conversation" data-active={active} data-conversation-id={conversation.id}>
      <Tooltip content={conversation.title}>
        <Button
          className="conversation-title"
          variant="ghost"
          aria-current={active ? 'page' : undefined}
          disabled={locked}
          title={conversation.title}
          onClick={onSelect}
        >
          {conversation.title}
        </Button>
      </Tooltip>
      <Popover
        label={`Actions for ${conversation.title}`}
        trigger={<MoreHorizontal size={17} aria-hidden />}
        triggerClassName="conversation-actions-trigger"
        open={menuOpen}
        onOpenChange={setMenuOpen}
      >
        <div className="conversation-actions">
          <div className="selector-title">{conversation.title}</div>
          <Button variant="ghost" disabled={locked} onClick={() => { setMenuOpen(false); onAction('pin') }}>
            {conversation.is_pinned ? <PinOff size={16} aria-hidden /> : <Pin size={16} aria-hidden />}
            {conversation.is_pinned ? 'Unpin' : 'Pin'}
          </Button>
          <Button variant="ghost" disabled={locked} onClick={() => { setMenuOpen(false); onAction('rename') }}>
            <Pencil size={16} aria-hidden /> Rename
          </Button>
          <Button variant="danger" disabled={locked} onClick={() => { setMenuOpen(false); onAction('delete') }}>
            <Trash2 size={16} aria-hidden /> Delete
          </Button>
        </div>
      </Popover>
    </div>
  )
}

export function ConversationSidebar({
  conversations, activeId, open, onOpenChange, locked, loading, error, onRetry,
  onNew, onSelect, onRename, onDelete, onPin, children,
}: Props) {
  const [mobile, setMobile] = useState(false)
  const [searchOpen, setSearchOpen] = useState(false)
  const [query, setQuery] = useState('')
  const [editing, setEditing] = useState<{ conversation: Conversation; action: 'rename' | 'delete' } | null>(null)
  const [title, setTitle] = useState('')
  const [mutationError, setMutationError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)
  const [now, setNow] = useState(() => new Date())
  const searchRef = useRef<HTMLInputElement>(null)
  const actionFocusRef = useRef<string | null>(null)
  const dialogOpen = editing !== null || searchOpen

  useEffect(() => {
    const media = window.matchMedia('(max-width: 600px)')
    const update = () => { setMobile(media.matches); if (media.matches) onOpenChange(false) }
    update()
    media.addEventListener('change', update)
    return () => media.removeEventListener('change', update)
  }, [onOpenChange])

  useEffect(() => {
    const timer = window.setInterval(() => setNow(new Date()), 60_000)
    return () => window.clearInterval(timer)
  }, [])

  useEffect(() => {
    const shortcut = (event: KeyboardEvent) => {
      if (!isConversationSearchShortcut(event) || dialogOpen || document.querySelector('dialog[open]:not(.sidebar-drawer)')) return
      event.preventDefault()
      if (mobile) onOpenChange(false)
      setQuery('')
      setSearchOpen(true)
    }
    document.addEventListener('keydown', shortcut)
    return () => document.removeEventListener('keydown', shortcut)
  }, [dialogOpen, mobile, onOpenChange])

  useEffect(() => {
    if (searchOpen) searchRef.current?.focus()
  }, [searchOpen])

  useEffect(() => {
    if (saving || editing || !actionFocusRef.current) return
    const row = document.querySelector<HTMLElement>(
      `[data-conversation-id="${CSS.escape(actionFocusRef.current)}"] .conversation-title`,
    )
    const fallback = document.querySelector<HTMLElement>('.sidebar .new-chat')
    ;(row ?? fallback)?.focus()
    actionFocusRef.current = null
  }, [saving, editing, conversations])

  const select = (id: string) => {
    onSelect(id)
    setSearchOpen(false)
    if (mobile) onOpenChange(false)
  }
  const action = async (conversation: Conversation, type: 'rename' | 'delete' | 'pin') => {
    actionFocusRef.current = conversation.id
    setMutationError(null)
    if (type !== 'pin') {
      setTitle(conversation.title)
      setEditing({ conversation, action: type })
      return
    }
    setSaving(true)
    try { await onPin(conversation.id, !conversation.is_pinned) }
    catch (err) { setMutationError((err as Error).message) }
    finally { setSaving(false) }
  }
  const submit = async () => {
    if (!editing || saving || locked) return
    setSaving(true)
    setMutationError(null)
    try {
      if (editing.action === 'rename') await onRename(editing.conversation.id, title.trim())
      else await onDelete(editing.conversation.id)
      setEditing(null)
    } catch (err) { setMutationError((err as Error).message) }
    finally { setSaving(false) }
  }
  const renderList = (search: boolean) => {
    const groups = groupConversations(conversations, search ? query : '', now)
    return (
      <>
        {loading && <p className="history-state" role="status">Loading conversations…</p>}
        {error && <div className="history-state" role="alert">
          <p>Could not load conversation history: {error}</p>
          <Button onClick={onRetry} disabled={loading}>Try again</Button>
        </div>}
        {!loading && !error && !groups.length && <p className="history-state" role="status">
          {search && query.trim() ? 'No conversations match your search.' : 'No conversations yet. Start a new chat.'}
        </p>}
        {groups.map(({ label, items }) => <section className="conversation-group" key={label} aria-label={label}>
          <h3>{label === 'Pinned' && <Pin size={12} aria-hidden />}{label}</h3>
          {items.map((conversation) => search
            ? <Button key={conversation.id} className="search-result" variant="ghost" title={conversation.title}
                aria-current={activeId === conversation.id ? 'page' : undefined}
                onClick={() => select(conversation.id)} disabled={locked}>{conversation.title}</Button>
            : <ConversationItem key={conversation.id} conversation={conversation} active={activeId === conversation.id}
                locked={locked || saving} onSelect={() => select(conversation.id)}
                onAction={(type) => { void action(conversation, type) }} />)}
        </section>)}
      </>
    )
  }
  const content = <>
    <div className="sidebar-brand">
      <Brand />
      {mobile && <IconButton label="Close conversation history" onClick={() => onOpenChange(false)}><X size={18} aria-hidden /></IconButton>}
    </div>
    <Button className="new-chat" disabled={locked} onClick={() => { onNew(); if (mobile) onOpenChange(false) }}>
      <Plus size={16} aria-hidden /> New chat
    </Button>
    <Button className="sidebar-search" variant="ghost" aria-label="Search conversations" onClick={() => {
      if (mobile) onOpenChange(false)
      setQuery('')
      setSearchOpen(true)
    }}>
      <Search size={16} aria-hidden /> Search chats <kbd aria-hidden>Ctrl/Cmd K</kbd>
    </Button>
    {mutationError && !editing && <p className="history-state" role="alert">{mutationError}</p>}
    <nav aria-label="Conversations">{renderList(false)}</nav>
    {children}
  </>

  return <>
    {mobile
      ? <Dialog open={open} onOpenChange={onOpenChange} title="Conversation history" className="sidebar-drawer">
          <div className="sidebar">{content}</div>
        </Dialog>
      : open && <aside className="sidebar" aria-label="Conversation history">{content}</aside>}
    <Dialog open={searchOpen} onOpenChange={setSearchOpen} title="Search conversations" className="conversation-search-dialog">
      <div className="dialog-toolbar">
        <label className="sr-only" htmlFor="conversation-search">Search conversation titles</label>
        <Input ref={searchRef} id="conversation-search" type="search" placeholder="Search conversation titles…"
          value={query} onChange={(event) => setQuery(event.target.value)} />
        <IconButton label="Close search" onClick={() => setSearchOpen(false)}><X size={18} aria-hidden /></IconButton>
      </div>
      <nav className="search-results" aria-label="Search results" aria-live="polite">{renderList(true)}</nav>
    </Dialog>
    <Dialog open={editing !== null} onOpenChange={(value) => { if (!value && !saving) setEditing(null) }}
      title={editing?.action === 'delete' ? 'Delete conversation?' : 'Rename conversation'}>
      <form onSubmit={(event) => { event.preventDefault(); void submit() }}>
        {editing?.action === 'delete'
          ? <p className="delete-confirmation">Delete “{editing.conversation.title}” and all its messages? This cannot be undone.</p>
          : <label>Conversation title<Input value={title} onChange={(event) => setTitle(event.target.value)}
              maxLength={200} required autoFocus disabled={saving} /></label>}
        {mutationError && <p role="alert" className="error">{mutationError}</p>}
        <div className="dialog-actions">
          <Button type="button" disabled={saving} onClick={() => setEditing(null)}>Cancel</Button>
          <Button type="submit" variant={editing?.action === 'delete' ? 'danger' : 'primary'}
            disabled={saving || locked || (editing?.action === 'rename' && !title.trim())}>
            {saving ? 'Saving…' : editing?.action === 'delete' ? 'Delete' : 'Save'}
          </Button>
        </div>
      </form>
    </Dialog>
  </>
}
