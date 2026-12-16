// Design tokens shared with apps/web (tailwind.config.js).
export const colors = {
  soil900: '#023902', soil800: '#064a0b', soil700: '#0d5c14', // Panta Mitra deep leaf green
  tomato500: '#f4432a', tomato600: '#e02d18', tomato100: '#ffe3dc', tomato700: '#bb2213',
  leaf500: '#2a9853', leaf600: '#1c7a41', leaf100: '#d8f3de', leaf50: '#effaf1', leaf700: '#186137',
  sun400: '#fdbb02', sun500: '#f5a70f', sun300: '#ffd36b',
  bg: '#f6f8f4', white: '#ffffff', stone100: '#f5f5f4', stone200: '#e7e5e4', stone400: '#a8a29e',
  stone500: '#78716c', stone700: '#44403c', violet600: '#7c3aed', sky100: '#e0f2fe', sky800: '#075985',
}

export const fonts = {
  display: 'PlusJakartaSans_800ExtraBold',
  displayBold: 'PlusJakartaSans_700Bold',
  body: 'Inter_400Regular',
  bodyMedium: 'Inter_500Medium',
  bodySemi: 'Inter_600SemiBold',
  bodyBold: 'Inter_700Bold',
  telugu: 'NotoSansTelugu_400Regular',
  teluguBold: 'NotoSansTelugu_700Bold',
}

export const radius = { sm: 12, md: 18, lg: 24, xl: 32 }
export const space = (n: number) => n * 4
export const TOUCH = 48 // ≥ 44 px touch targets (WCAG 2.5.5)
