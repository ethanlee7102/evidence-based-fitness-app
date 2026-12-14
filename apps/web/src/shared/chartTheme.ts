/**
 * Design tokens as literal colours for chart libraries (recharts writes SVG
 * attributes, which do not resolve CSS variables). Keep in sync with the
 * variables in src/index.css.
 */
export const chartTheme = {
  grid: 'rgba(237, 237, 237, 0.08)', // line
  axis: 'rgba(237, 237, 237, 0.14)', // line-strong
  tick: '#8a8a90', // fg-3
  label: '#a1a1a6', // fg-2
  tooltipBg: '#1d1d20', // raised
  series: '#6e9bff', // accent-text: the one series that matters
  seriesMuted: 'rgba(237, 237, 237, 0.16)', // fg at low alpha: context bars beside the series
  cursor: 'rgba(237, 237, 237, 0.04)', // hover band behind a bar
  fontMono: '"Geist Mono Variable", ui-monospace, monospace',
  plates: {
    red: '#d9483b',
    blue: '#4a7fe0',
    yellow: '#e6c13a',
    green: '#3fa564',
  },
} as const
