/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,jsx}'],
  theme: {
    extend: {
      colors: {
        leaf: { 50:'#effaf1',100:'#d8f3de',200:'#b3e6c0',300:'#7fd198',400:'#4cb56f',500:'#2a9853',600:'#1c7a41',700:'#186137',800:'#164d2e',900:'#123f27',950:'#08231595' },
        tomato: { 50:'#fff3f0',100:'#ffe3dc',200:'#ffc6b8',300:'#ff9c84',400:'#ff6a4a',500:'#f4432a',600:'#e02d18',700:'#bb2213',800:'#9a2016',900:'#7f2118' },
        sun: { 300:'#ffd36b',400:'#fdbb02',500:'#f5a70f' },  // golden yellow from the Panta Mitra logo
        soil: { 900:'#023902', 800:'#064a0b', 700:'#0d5c14' },  // deep leaf green from the Panta Mitra logo
      },
      fontFamily: {
        display: ['"Plus Jakarta Sans"', 'system-ui', 'sans-serif'],
        sans: ['Inter', 'system-ui', 'sans-serif'],
        telugu: ['"Noto Sans Telugu"', 'sans-serif'],
      },
      keyframes: {
        marquee: { '0%': { transform: 'translateX(0)' }, '100%': { transform: 'translateX(-50%)' } },
        pulsering: { '0%': { transform: 'scale(1)', opacity: .6 }, '100%': { transform: 'scale(1.9)', opacity: 0 } },
      },
      animation: {
        marquee: 'marquee 35s linear infinite',
        pulsering: 'pulsering 1.8s ease-out infinite',
      },
    },
  },
  plugins: [],
}
