interface LoadingProps {
  /** shown under the spinner; screen readers hear "Loading" either way */
  text?: string
  size?: 'sm' | 'md' | 'lg'
  /** classes for the wrapper, e.g. padding */
  className?: string
}

const SIZES = {
  sm: 'h-6 w-6',
  md: 'h-8 w-8',
  lg: 'h-12 w-12',
} as const

export function Loading({ text, size = 'md', className = '' }: LoadingProps) {
  return (
    <div role="status" className={`flex flex-col items-center justify-center gap-4 ${className}`}>
      <div className={`${SIZES[size]} animate-spin rounded-full border-2 border-accent border-t-transparent`} aria-hidden="true" />
      {text ? <p className="text-fg-2">{text}</p> : <span className="sr-only">Loading</span>}
    </div>
  )
}
