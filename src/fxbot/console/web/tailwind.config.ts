import type { Config } from 'tailwindcss'
import animate from 'tailwindcss-animate'

export default {
  darkMode: ['class'],
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        border: 'hsl(var(--border))',
        input: 'hsl(var(--input))',
        ring: 'hsl(var(--ring))',
        background: 'hsl(var(--background))',
        foreground: 'hsl(var(--foreground))',
        primary: { DEFAULT: 'hsl(var(--primary))', foreground: 'hsl(var(--primary-foreground))' },
        secondary: {
          DEFAULT: 'hsl(var(--secondary))',
          foreground: 'hsl(var(--secondary-foreground))',
        },
        destructive: {
          DEFAULT: 'hsl(var(--destructive))',
          foreground: 'hsl(var(--destructive-foreground))',
        },
        muted: { DEFAULT: 'hsl(var(--muted))', foreground: 'hsl(var(--muted-foreground))' },
        accent: { DEFAULT: 'hsl(var(--accent))', foreground: 'hsl(var(--accent-foreground))' },
        popover: { DEFAULT: 'hsl(var(--popover))', foreground: 'hsl(var(--popover-foreground))' },
        card: { DEFAULT: 'hsl(var(--card))', foreground: 'hsl(var(--card-foreground))' },
        sidebar: {
          DEFAULT: 'hsl(var(--sidebar-background))',
          foreground: 'hsl(var(--sidebar-foreground))',
          primary: 'hsl(var(--sidebar-primary))',
          'primary-foreground': 'hsl(var(--sidebar-primary-foreground))',
          accent: 'hsl(var(--sidebar-accent))',
          'accent-foreground': 'hsl(var(--sidebar-accent-foreground))',
          border: 'hsl(var(--sidebar-border))',
          ring: 'hsl(var(--sidebar-ring))',
        },
        chart: {
          1: 'hsl(var(--chart-1))',
          2: 'hsl(var(--chart-2))',
          3: 'hsl(var(--chart-3))',
          4: 'hsl(var(--chart-4))',
          5: 'hsl(var(--chart-5))',
        },
      },
      borderRadius: {
        sm: 'max(0px, calc(var(--radius) - 4px))',
        DEFAULT: 'max(0px, calc(var(--radius) - 2px))',
        md: 'max(0px, calc(var(--radius) - 2px))',
        lg: 'var(--radius)',
        xl: 'var(--radius)',
        '2xl': 'var(--radius)',
        '3xl': 'var(--radius)',
      },
      keyframes: {
        'accordion-down': {
          from: { height: '0' },
          to: { height: 'var(--radix-accordion-content-height)' },
        },
        'accordion-up': {
          from: { height: 'var(--radix-accordion-content-height)' },
          to: { height: '0' },
        },
        // 侧边栏图标 hover 微动画：播放一次后回到原位（末帧 = 恒等变换）
        'sidebar-icon-pop': {
          '0%': { transform: 'scale(1)' },
          '35%': { transform: 'scale(1.22)' },
          '60%': { transform: 'scale(0.9)' },
          '100%': { transform: 'scale(1)' },
        },
        'sidebar-icon-bounce': {
          '0%, 100%': { transform: 'translateY(0)' },
          '30%': { transform: 'translateY(-3px)' },
          '55%': { transform: 'translateY(1px)' },
          '75%': { transform: 'translateY(-1px)' },
        },
        'sidebar-icon-wiggle': {
          '0%, 100%': { transform: 'rotate(0deg)' },
          '20%': { transform: 'rotate(-12deg)' },
          '40%': { transform: 'rotate(10deg)' },
          '60%': { transform: 'rotate(-6deg)' },
          '80%': { transform: 'rotate(4deg)' },
        },
        'sidebar-icon-spin': {
          '0%': { transform: 'rotate(0deg)' },
          '55%': { transform: 'rotate(200deg)' },
          '100%': { transform: 'rotate(360deg)' },
        },
        'sidebar-icon-pulse': {
          '0%, 100%': { transform: 'scale(1)', opacity: '1' },
          '40%': { transform: 'scale(1.18)', opacity: '0.85' },
          '70%': { transform: 'scale(0.96)', opacity: '1' },
        },
        'sidebar-icon-tilt': {
          '0%, 100%': { transform: 'rotate(0deg) translateX(0)' },
          '30%': { transform: 'rotate(-8deg) translateX(-1px)' },
          '60%': { transform: 'rotate(6deg) translateX(1px)' },
        },
        'sidebar-icon-nudge': {
          '0%, 100%': { transform: 'translateX(0)' },
          '40%': { transform: 'translateX(3px)' },
          '70%': { transform: 'translateX(-1px)' },
        },
      },
      animation: {
        'accordion-down': 'accordion-down 0.2s ease-out',
        'accordion-up': 'accordion-up 0.2s ease-out',
        'sidebar-icon-pop': 'sidebar-icon-pop 0.45s cubic-bezier(0.34, 1.4, 0.64, 1) both',
        'sidebar-icon-bounce': 'sidebar-icon-bounce 0.5s ease-out both',
        'sidebar-icon-wiggle': 'sidebar-icon-wiggle 0.5s ease-in-out both',
        'sidebar-icon-spin': 'sidebar-icon-spin 0.55s cubic-bezier(0.34, 1.2, 0.64, 1) both',
        'sidebar-icon-pulse': 'sidebar-icon-pulse 0.45s ease-out both',
        'sidebar-icon-tilt': 'sidebar-icon-tilt 0.45s ease-out both',
        'sidebar-icon-nudge': 'sidebar-icon-nudge 0.4s ease-out both',
      },
      transitionTimingFunction: {
        'out-soft': 'cubic-bezier(0.4, 0, 0.2, 1)',
        'in-out-soft': 'cubic-bezier(0.45, 0, 0.55, 1)',
      },
      boxShadow: {
        '2xs': '0 1px 2px 0 hsl(0 0% 0% / 0.04)',
        xs: '0 1px 2px 0 hsl(0 0% 0% / 0.05)',
        sm: '0 1px 3px 0 hsl(0 0% 0% / 0.08), 0 1px 2px -1px hsl(0 0% 0% / 0.08)',
        md: '0 4px 6px -1px hsl(0 0% 0% / 0.08), 0 2px 4px -2px hsl(0 0% 0% / 0.06)',
        lg: '0 10px 15px -3px hsl(0 0% 0% / 0.08), 0 4px 6px -4px hsl(0 0% 0% / 0.06)',
        xl: '0 20px 25px -5px hsl(0 0% 0% / 0.1), 0 8px 10px -6px hsl(0 0% 0% / 0.06)',
        '2xl': '0 25px 50px -12px hsl(0 0% 0% / 0.25)',
      },
      fontSize: {
        '2xs': ['0.6875rem', { lineHeight: '1rem' }],
      },
      fontFamily: {
        sans: ['MiSans VF', 'Twemoji Mozilla', 'system-ui', 'sans-serif'],
      },
    },
  },
  plugins: [animate],
} satisfies Config
