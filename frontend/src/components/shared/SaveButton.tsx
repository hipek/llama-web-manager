'use client'

interface Props {
  dirty: boolean
  onSave: () => void
  label?: string
  className?: string
}

export function SaveButton({ dirty, onSave, label = 'Save', className = '' }: Props) {
  return (
    <button
      onClick={onSave}
      disabled={!dirty}
      className={`btn btn-primary ${className}`.trim()}
    >
      {label}
    </button>
  )
}