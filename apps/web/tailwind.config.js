/** @type {import('tailwindcss').Config} */

// Design tokens. Values live as CSS variables in src/index.css (RGB channels,
// so opacity modifiers like bg-accent/20 work); components use only these roles.
const rgb = (name) => `rgb(var(--${name}) / <alpha-value>)`

export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  theme: {
    extend: {
      colors: {
        // Neutral surfaces, darkest to lightest
        sunken: rgb('sunken'), // sidebars, tab bar
        canvas: rgb('canvas'), // page background
        surface: rgb('surface'), // cards, dialogs
        raised: rgb('raised'), // inputs, active rows, hover on cards
        'raised-2': rgb('raised-2'), // hover on raised controls
        // Text roles
        fg: rgb('fg'), // primary
        'fg-2': rgb('fg-2'), // secondary
        'fg-3': rgb('fg-3'), // muted: meta, captions, placeholders
        // Hairlines: primary text at low opacity
        line: 'rgb(var(--fg) / 0.08)',
        'line-strong': 'rgb(var(--fg) / 0.14)',
        // The one accent. DEFAULT is a fill (white text on it passes 4.5:1);
        // -text is the lighter shade for accent-coloured text on dark surfaces.
        accent: {
          DEFAULT: rgb('accent'),
          hover: rgb('accent-hover'),
          text: rgb('accent-text'),
          'text-hover': rgb('accent-text-hover'),
        },
        // Meaning only
        positive: rgb('positive'),
        negative: {
          DEFAULT: rgb('negative'),
          strong: rgb('negative-strong'),
        },
        warning: rgb('warning'),
        // Competition-plate colours, for charts and categories only (not chrome)
        plate: {
          red: rgb('plate-red'),
          blue: rgb('plate-blue'),
          yellow: rgb('plate-yellow'),
          green: rgb('plate-green'),
        },
      },
      fontFamily: {
        sans: ['"Instrument Sans Variable"', 'ui-sans-serif', 'system-ui', 'sans-serif'],
        mono: ['"Geist Mono Variable"', 'ui-monospace', 'SFMono-Regular', 'Menlo', 'monospace'],
      },
      fontSize: {
        // Page titles: 32px (Tailwind's default 3xl is 30px)
        '3xl': ['2rem', { lineHeight: '1.15' }],
      },
      boxShadow: {
        // Dark theme: depth comes from surface steps; only floating layers get a shadow.
        overlay: '0 16px 48px rgb(0 0 0 / 0.45)',
      },
      transitionTimingFunction: {
        DEFAULT: 'cubic-bezier(0.22, 1, 0.36, 1)',
      },
      transitionDuration: {
        DEFAULT: '150ms',
      },
    },
  },
  plugins: [],
}
