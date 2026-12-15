import { router } from 'expo-router'
import { Image } from 'expo-image'
import { Pressable, Text, View } from 'react-native'
import { Screen, Txt } from '../components/ui'
import { useI18n, type Lang } from '../lib/i18n'
import { colors, fonts } from '../lib/theme'

export default function LanguageSelect() {
  const { setLang } = useI18n()
  const pick = (l: Lang) => { setLang(l); router.replace('/') }
  return (
    <Screen dark scroll={false} style={{ flex: 1, justifyContent: 'center' }}>
      <View style={{ alignSelf: 'center', backgroundColor: colors.white, borderRadius: 28, padding: 14 }}>
        <Image source={require('../../assets/images/panta-mitra-logo.png')} style={{ width: 220, height: 180 }} contentFit="contain"
          accessibilityLabel="Panta Mitra – పంట మిత్ర – Your Friend for Every Harvest" />
      </View>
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
