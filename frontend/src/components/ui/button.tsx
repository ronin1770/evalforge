import type { ButtonHTMLAttributes } from 'react';
export function Button({
  className = '',
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <button
      className={`rounded-lg bg-[var(--accent)] px-4 py-2 font-medium text-white focus-visible:outline ${className}`}
      {...props}
    />
  );
}
