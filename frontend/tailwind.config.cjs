/** @type {import('tailwindcss').Config} */
module.exports = {
  content: ['./index.html', './src/**/*.{vue,js,ts}'],
  theme: {
    extend: {
      colors: {
        feishu: {
          blue: '#3370FF',
          hover: '#2860E1',
          soft: '#EBF2FF',
          bubble: '#E1EAFF',
          rail: '#1B2336',
          ink: '#1F2329',
          sub: '#646A73',
          muted: '#8F959E',
          line: '#DEE0E3',
          canvas: '#FAFAFB',
        },
      },
    },
  },
  plugins: [],
}
