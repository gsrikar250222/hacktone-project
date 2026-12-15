import { View } from 'react-native'
import { colors } from '../lib/theme'
import { Txt } from './ui'

export function Steps({ step, title, total = 4 }: { step: number; title: string; total?: number }) {
  return (
    <View style={{ gap: 10 }}>
      <View style={{ flexDirection: 'row', gap: 6 }} accessibilityLabel={`Step ${step} of ${total}`}>
        {Array.from({ length: total }, (_, k) => k + 1).map((i) => <View key={i} style={{ flex: 1, height: 6, borderRadius: 3, backgroundColor: i <= step ? colors.tomato500 : colors.stone200 }} />)}
      </View>
      <Txt variant="title">{title}</Txt>
    </View>
  )
}
