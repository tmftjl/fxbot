import { useState } from 'react'
import { Eye, EyeOff } from 'lucide-react'

import { cn } from '@/lib/utils'
import { Input } from '@/components/ui/input'

interface SecretInputProps {
  value: string
  onChange: (value: string) => void
  placeholder?: string
  disabled?: boolean
  className?: string
  id?: string
}

/**
 * 配置密钥输入：默认遮蔽、可切换显示。
 * 遮蔽使用 type="password" + new-password，避免依赖 -webkit-text-security
 * 在部分浏览器不生效导致明文展示，同时减少密码管理器自动填充。
 */
export function SecretInput({
  value,
  onChange,
  placeholder,
  disabled,
  className,
  id,
}: SecretInputProps) {
  const [show, setShow] = useState(false)
  const [readOnly, setReadOnly] = useState(true)

  return (
    <div className="relative">
      <Input
        id={id}
        type={show ? 'text' : 'password'}
        value={value}
        readOnly={readOnly}
        disabled={disabled}
        placeholder={placeholder}
        autoComplete="new-password"
        autoCorrect="off"
        autoCapitalize="off"
        spellCheck={false}
        data-1p-ignore="true"
        data-lpignore="true"
        data-form-type="other"
        data-bwignore="true"
        onFocus={() => setReadOnly(false)}
        onChange={(event) => onChange(event.target.value)}
        className={cn('bg-background pr-10', className)}
      />
      <button
        type="button"
        onClick={() => setShow((prev) => !prev)}
        className="absolute right-2 top-1/2 -translate-y-1/2 rounded p-1 text-muted-foreground transition-colors hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        tabIndex={-1}
        aria-label={show ? '隐藏密钥' : '显示密钥'}
      >
        {show ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
      </button>
    </div>
  )
}
