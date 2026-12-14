import { router } from 'expo-router'
import { Pressable, Text, View } from 'react-native'
import { Screen, Txt } from '../components/ui'
import { useI18n, type Lang } from '../lib/i18n'
import { colors, fonts } from '../lib/theme'

export default function LanguageSelect() {
  const { setLang } = useI18n()
  const pick = (l: Lang) => { setLang(l); router.replace('/') }
  return (
    <Screen dark scroll={false} style={{ flex: 1, justifyContent: 'center' }}>
      <Text style={{ fontSize: 56, textAlign: 'center' }}>🍅</Text>
      <Txt variant="title" style={{ color: colors.white, textAlign: 'center' }}>Harvest Rescue</Txt>
      <Txt style={{ color: '#ffffffaa', textAlign: 'center' }}>Choose your language · మీ భాషను ఎంచుకోండి</Txt>
      <View style={{ gap: 14, marginTop: 24 }}>
        {([['te', 'తెలుగు', fonts.teluguBold], ['en', 'English', fonts.display]] as const).map(([l, label, f]) => (
          <Pressable key={l} accessibilityRole="button" accessibilityLabel={label} onPress={() => pick(l)}
            style={({ pressed }) => ({ minHeight: 72, borderRadius: 24, backgroundColor: pressed ? '#ffffff30' : '#ffffff18', alignItems: 'center', justifyContent: 'center' })}>
            <Text style={{ color: colors.white, fontSize: 28, fontFamily: f }}>{label}</Text>
          </Pressable>
        ))}
      </View>
    </Screen>
  )
}
