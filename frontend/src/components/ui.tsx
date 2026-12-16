import {
  cloneElement,
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
  type ButtonHTMLAttributes,
  type ComponentPropsWithRef,
  type ReactElement,
  type ReactNode,
  type SelectHTMLAttributes,
} from 'react'
import { createPortal } from 'react-dom'
import { getPopoverPosition } from '../lib/popover-position'
import { getTooltipPosition } from '../lib/tooltip-position'

type ButtonVariant = 'primary' | 'secondary' | 'ghost' | 'danger'

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant
}

export function Button({
  className = '',
  variant = 'secondary',
  ...props
}: ButtonProps) {
  return <button className={`ui-button ${className}`} data-variant={variant} {...props} />
}

interface IconButtonProps extends ButtonProps {
  label: string
}

export function IconButton({ className = '', label, ...props }: IconButtonProps) {
  return (
    <Button
      className={`ui-icon-button ${className}`}
      variant="ghost"
      aria-label={label}
      {...props}
    />
  )
}

export function Input({ className = '', ...props }: ComponentPropsWithRef<'input'>) {
  return <input className={`ui-input ${className}`} {...props} />
}

export function Textarea({
  className = '',
  ...props
}: ComponentPropsWithRef<'textarea'>) {
  return <textarea className={`ui-textarea ${className}`} {...props} />
}

export function Dropdown({
  className = '',
  ...props
}: SelectHTMLAttributes<HTMLSelectElement>) {
  return <select className={`ui-dropdown ${className}`} {...props} />
}

interface TooltipProps {
  content: string
  className?: string
  children: ReactElement<{ 'aria-describedby'?: string }>
}

export function Tooltip({ content, className = '', children }: TooltipProps) {
  const id = useId()
  const triggerRef = useRef<HTMLSpanElement>(null)
  const tooltipRef = useRef<HTMLSpanElement>(null)
  const [hovered, setHovered] = useState(false)
  const [focused, setFocused] = useState(false)
  const [dismissed, setDismissed] = useState(false)
  const [position, setPosition] = useState<{ left: number; top: number } | null>(null)
  const [portalTarget, setPortalTarget] = useState<Element | null>(null)
  const open = (hovered || focused) && !dismissed
  const describedBy = [children.props['aria-describedby'], open ? id : undefined].filter(Boolean).join(' ') || undefined

  useEffect(() => {
    if (!open) return
    const dismiss = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setHovered(triggerRef.current?.matches(':hover') ?? false)
        setDismissed(true)
      }
    }
    document.addEventListener('keydown', dismiss)
    return () => document.removeEventListener('keydown', dismiss)
  }, [open])

  useLayoutEffect(() => {
    if (!open) return
    setPortalTarget(triggerRef.current?.closest('dialog') ?? document.body)
    const updatePosition = () => {
      if (!triggerRef.current || !tooltipRef.current) return
      setPosition(getTooltipPosition(
        triggerRef.current.getBoundingClientRect(),
        tooltipRef.current.getBoundingClientRect(),
        { width: window.innerWidth, height: window.innerHeight },
      ))
    }
    updatePosition()
    window.addEventListener('resize', updatePosition)
    window.addEventListener('scroll', updatePosition, true)
    return () => {
      window.removeEventListener('resize', updatePosition)
      window.removeEventListener('scroll', updatePosition, true)
    }
  }, [open, content])

  return (
    <span
      className={`ui-tooltip ${className}`}
      ref={triggerRef}
      onPointerEnter={() => {
        if (!hovered && !focused) setDismissed(false)
        setHovered(true)
      }}
      onPointerLeave={() => setHovered(false)}
      onFocus={() => {
        if (!hovered && !focused) setDismissed(false)
        setFocused(true)
      }}
      onBlur={() => setFocused(false)}
    >
      {cloneElement(children, { 'aria-describedby': describedBy })}
      {open && createPortal(
        <span
          ref={tooltipRef}
          className="ui-tooltip-positioner"
          style={{ left: position?.left ?? 0, top: position?.top ?? 0, visibility: position ? 'visible' : 'hidden' }}
        >
          <span className="ui-tooltip-content" id={id} role="tooltip">{content}</span>
        </span>,
        portalTarget ?? document.body,
      )}
    </span>
  )
}

interface PopoverProps {
  label: string
  trigger: ReactNode
  triggerClassName?: string
  showTriggerTooltip?: boolean
  open: boolean
  onOpenChange: (open: boolean) => void
  onOpen?: () => void
  children: ReactNode
}

export function Popover({
  label,
  trigger,
  triggerClassName = '',
  showTriggerTooltip = true,
  open,
  onOpenChange,
  onOpen,
  children,
}: PopoverProps) {
  const rootRef = useRef<HTMLDivElement>(null)
  const triggerRef = useRef<HTMLButtonElement>(null)
  const contentRef = useRef<HTMLDivElement>(null)
  const [position, setPosition] = useState<ReturnType<typeof getPopoverPosition> | null>(null)
  const [portalTarget, setPortalTarget] = useState<Element | null>(null)
  const hasPosition = position !== null
  const contentId = useId()

  useEffect(() => {
    if (!open) return
    const closeOnOutsidePointer = (event: PointerEvent) => {
      const target = event.target as Node
      if (!rootRef.current?.contains(target) && !contentRef.current?.contains(target)) onOpenChange(false)
    }
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key !== 'Escape'
        || !(event.target instanceof Node)
        || (!rootRef.current?.contains(event.target) && !contentRef.current?.contains(event.target))) return
      event.preventDefault()
      event.stopPropagation()
      onOpenChange(false)
      triggerRef.current?.focus()
    }
    document.addEventListener('pointerdown', closeOnOutsidePointer)
    document.addEventListener('keydown', closeOnEscape)
    return () => {
      document.removeEventListener('pointerdown', closeOnOutsidePointer)
      document.removeEventListener('keydown', closeOnEscape)
    }
  }, [onOpenChange, open])

  useLayoutEffect(() => {
    if (!open) return
    setPortalTarget(triggerRef.current?.closest('dialog') ?? document.body)
    const updatePosition = () => {
      const trigger = triggerRef.current
      if (!trigger) return
      const anchor = trigger.closest('.composer, .conversation') ?? trigger
      setPosition(getPopoverPosition(
        trigger.getBoundingClientRect(),
        anchor.getBoundingClientRect(),
        { width: window.innerWidth, height: window.innerHeight },
      ))
    }
    updatePosition()
    const anchor = triggerRef.current?.closest('.composer')
    const observer = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(updatePosition)
    if (anchor) observer?.observe(anchor)
    window.addEventListener('resize', updatePosition)
    window.addEventListener('scroll', updatePosition, true)
    return () => {
      observer?.disconnect()
      window.removeEventListener('resize', updatePosition)
      window.removeEventListener('scroll', updatePosition, true)
    }
  }, [open])

  useLayoutEffect(() => {
    if (open && hasPosition) contentRef.current?.focus({ preventScroll: true })
  }, [open, hasPosition, portalTarget])

  return (
    <div className="ui-popover-root" ref={rootRef}>
      <button
        ref={triggerRef}
        type="button"
        className={`ui-popover-trigger ${triggerClassName}`}
        onClick={() => {
          if (!open) onOpen?.()
          onOpenChange(!open)
        }}
        aria-label={label}
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-controls={contentId}
        title={showTriggerTooltip ? label : undefined}
      >
        {trigger}
      </button>
      {open && createPortal(
        <div
          ref={contentRef}
          className="ui-popover-content"
          id={contentId}
          role="dialog"
          aria-label={label}
          tabIndex={-1}
          style={{ ...position, visibility: position ? 'visible' : 'hidden' }}
          onKeyDown={(event) => {
            if (event.key !== 'Tab') return
            const content = contentRef.current
            if (!content) return
            const controls = Array.from(content.querySelectorAll<HTMLElement>(
              'button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled), a[href], [tabindex]:not([tabindex="-1"])',
            )).filter((element) => {
              if (!(element instanceof HTMLInputElement) || element.type !== 'radio') return true
              const checked = Array.from(content.querySelectorAll<HTMLInputElement>('input[type="radio"]:checked'))
                .find((radio) => radio.name === element.name)
              return checked ? element === checked : element === content.querySelector(`input[type="radio"][name="${CSS.escape(element.name)}"]`)
            })
            const active = document.activeElement
            const leavingBackward = event.shiftKey && (active === content || active === controls[0])
            const leavingForward = !event.shiftKey && (active === controls[controls.length - 1] || (active === content && controls.length === 0))
            if (leavingBackward || leavingForward) {
              if (leavingBackward) event.preventDefault()
              triggerRef.current?.focus()
              onOpenChange(false)
            }
          }}
        >
          {children}
        </div>,
        portalTarget ?? document.body,
      )}
    </div>
  )
}

interface DialogProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  title: string
  children: ReactNode
  className?: string
}

export function Dialog({ open, onOpenChange, title, children, className = '' }: DialogProps) {
  const dialogRef = useRef<HTMLDialogElement>(null)
  const titleId = useId()

  useEffect(() => {
    const dialog = dialogRef.current
    if (!dialog) return
    if (open && !dialog.open) dialog.showModal()
    if (!open && dialog.open) dialog.close()
  }, [open])

  return (
    <dialog
      className={`ui-dialog ${className}`}
      ref={dialogRef}
      aria-labelledby={titleId}
      onCancel={(event) => {
        event.preventDefault()
        onOpenChange(false)
      }}
      onClose={() => {
        if (open) onOpenChange(false)
      }}
    >
      <h2 id={titleId}>{title}</h2>
      {children}
    </dialog>
  )
}
