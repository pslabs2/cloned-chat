import {
  cloneElement,
  useEffect,
  useId,
  useRef,
  type ButtonHTMLAttributes,
  type InputHTMLAttributes,
  type ReactElement,
  type ReactNode,
  type SelectHTMLAttributes,
  type TextareaHTMLAttributes,
} from 'react'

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
      title={label}
      {...props}
    />
  )
}

export function Input({ className = '', ...props }: InputHTMLAttributes<HTMLInputElement>) {
  return <input className={`ui-input ${className}`} {...props} />
}

export function Textarea({
  className = '',
  ...props
}: TextareaHTMLAttributes<HTMLTextAreaElement>) {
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
  children: ReactElement<{ 'aria-describedby'?: string }>
}

export function Tooltip({ content, children }: TooltipProps) {
  const id = useId()
  const describedBy = [children.props['aria-describedby'], id].filter(Boolean).join(' ')
  return (
    <span className="ui-tooltip">
      {cloneElement(children, { 'aria-describedby': describedBy })}
      <span className="ui-tooltip-content" id={id} role="tooltip">{content}</span>
    </span>
  )
}

interface PopoverProps {
  label: string
  trigger: ReactNode
  triggerClassName?: string
  open: boolean
  onOpenChange: (open: boolean) => void
  onOpen?: () => void
  children: ReactNode
}

export function Popover({
  label,
  trigger,
  triggerClassName = '',
  open,
  onOpenChange,
  onOpen,
  children,
}: PopoverProps) {
  const rootRef = useRef<HTMLDivElement>(null)
  const triggerRef = useRef<HTMLButtonElement>(null)
  const contentId = useId()

  useEffect(() => {
    if (!open) return
    const closeOnOutsidePointer = (event: PointerEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) onOpenChange(false)
    }
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key !== 'Escape') return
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
        title={label}
      >
        {trigger}
      </button>
      {open && (
        <div className="ui-popover-content" id={contentId} role="dialog" aria-label={label}>
          {children}
        </div>
      )}
    </div>
  )
}

interface DialogProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  title: string
  children: ReactNode
}

export function Dialog({ open, onOpenChange, title, children }: DialogProps) {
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
      className="ui-dialog"
      ref={dialogRef}
      aria-labelledby={titleId}
      onClose={() => {
        if (open) onOpenChange(false)
      }}
    >
      <h2 id={titleId}>{title}</h2>
      {children}
    </dialog>
  )
}
