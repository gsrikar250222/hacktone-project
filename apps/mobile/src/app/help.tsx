import { router } from 'expo-router'
import { Linking } from 'react-native'
import { Button, Card, Screen, Txt } from '../components/ui'
import { useI18n } from '../lib/i18n'

const FAQ = {
  en: [
    ['How is my money calculated?', 'Buyer price × kg, minus transport (fixed + per km) and handling. Every number comes from the buyer offer and your FPO cost settings.'],
    ['What if a buyer cancels?', 'We make a new plan automatically and show you what changed. The old plan is kept.'],
    ['What if no buyer fits?', 'We say so honestly and show the best real option, usually the local mandi.'],
  ],
  te: [
    ['నా డబ్బు ఎలా లెక్కిస్తారు?', 'కొనుగోలుదారు ధర × కిలోలు, రవాణా (స్థిర + కి.మీ.కు) మరియు లోడింగ్ ఖర్చులు తీసివేసి. ప్రతి సంఖ్య కొనుగోలుదారు ఆఫర్ మరియు మీ FPO ఖర్చు సెట్టింగ్‌ల నుండి వస్తుంది.'],
    ['కొనుగోలుదారు రద్దు చేస్తే?', 'ఆటోమేటిక్‌గా కొత్త ప్రణాళిక తయారు చేసి ఏమి మారిందో చూపిస్తాం. పాత ప్రణాళిక భద్రంగా ఉంటుంది.'],
    ['ఏ కొనుగోలుదారూ సరిపోకపోతే?', 'నిజాయితీగా చెబుతాం మరియు ఉత్తమ నిజమైన మార్గం చూపిస్తాం, సాధారణంగా స్థానిక మండి.'],
  ],
}

export default function Help() {
  const { t, lang } = useI18n()
  const fpoPhone = process.env.EXPO_PUBLIC_FPO_HELPLINE
  return (
    <Screen>
      <Txt variant="title">{t.help}</Txt>
      {fpoPhone && <Button title={`📞 ${t.callFpo}`} variant="secondary" onPress={() => Linking.openURL(`tel:${fpoPhone}`)} />}
      <Txt variant="h2">{t.faq}</Txt>
      {FAQ[lang ?? 'en'].map(([q, a]) => <Card key={q}><Txt variant="bold">{q}</Txt><Txt>{a}</Txt></Card>)}
      <Button variant="ghost" title={t.back} onPress={() => router.back()} />
    </Screen>
  )
}
