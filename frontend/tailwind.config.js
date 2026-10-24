export default {
  content: ['./index.html', './src/**/*.{js,jsx}'],
  theme: {
    extend: {
      colors: {
        charcoal: '#1c1917',
        'charcoal-light': '#292524',
        'charcoal-dark': '#0c0a09',
        teal: '#06b6d4',
        'teal-dim': '#164e63',
        stone: '#a8a29e',
        'stone-dim': '#78716c',
      },
      fontFamily: {
        mono: ['Space Mono', 'monospace'],
        sans: ['DM Sans', 'sans-serif'],
      },
    },
  },
  plugins: [],
}