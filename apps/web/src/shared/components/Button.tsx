import { ButtonHTMLAttributes } from 'react'

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: 'primary' | 'secondary' | 'ghost' | 'danger'
  size?: 'sm' | 'md' | 'lg'
}

export function Button({
  variant = 'primary',
  size = 'md',
  className = '',
  disabled,
  children,
  ...props
}: ButtonProps) {
  const baseStyles = 'font-medium rounded-lg transition-colors disabled:cursor-not-allowed'

  const variants = {
    primary: 'bg-accent hover:bg-accent-hover disabled:bg-raised-2 text-white',
    secondary: 'bg-raised hover:bg-raised-2 disabled:bg-raised disabled:text-fg-3 text-fg',
    ghost: 'text-fg-2 hover:text-fg',
    danger: 'bg-negative-strong hover:bg-negative-strong/85 disabled:bg-raised-2 text-white',
  }

  const sizes = {
    sm: 'px-3 py-1.5 text-sm',
    md: 'px-4 py-2',
    lg: 'px-6 py-3',
  }

  return (
    <button
      className={`${baseStyles} ${variants[variant]} ${sizes[size]} ${className}`}
      disabled={disabled}
      {...props}
    >
      {children}
    </button>
  )
}
