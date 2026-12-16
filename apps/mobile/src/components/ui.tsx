import { useEffect, type ReactNode } from 'react'
import {
  ActivityIndicator, Pressable, ScrollView, StyleSheet, Text, TextInput, View,
  type StyleProp, type TextInputProps, type TextStyle, type ViewStyle,
} from 'react-native'
import Animated, { FadeInDown, useAnimatedStyle, useSharedValue, withRepeat, withTiming, Easing, useReducedMotion } from 'react-native-reanimated'
import { SafeAreaView } from 'react-native-safe-area-context'
import * as Haptics from 'expo-haptics'
import { colors, fonts, radius, TOUCH } from '../lib/theme'
import { useI18n } from '../lib/i18n'
import { useOnline } from '../lib/offline'

export function Txt({ children, style, variant = 'body', numberOfLines }: {
  children: ReactNode; style?: StyleProp<TextStyle>; variant?: 'title' | 'h2' | 'body' | 'bold' | 'small' | 'label'; numberOfLines?: number
}) {
  const { lang } = useI18n()
  const te = lang === 'te'
  const v = {
    title: { fontFamily: te ? fonts.teluguBold : fonts.display, fontSize: 28, lineHeight: te ? 42 : 34 },
    h2: { fontFamily: te ? fonts.teluguBold : fonts.displayBold, fontSize: 20, lineHeight: te ? 32 : 26 },
    body: { fontFamily: te ? fonts.telugu : fonts.body, fontSize: 16, lineHeight: te ? 26 : 22 },
    bold: { fontFamily: te ? fonts.teluguBold : fonts.bodyBold, fontSize: 16, lineHeight: te ? 26 : 22 },
    small: { fontFamily: te ? fonts.telugu : fonts.body, fontSize: 13, lineHeight: te ? 22 : 18, color: colors.stone500 },
    label: { fontFamily: te ? fonts.teluguBold : fonts.bodySemi, fontSize: 14, lineHeight: te ? 24 : 20, color: colors.stone700 },
  }[variant]
  return <Text maxFontSizeMultiplier={1.8} numberOfLines={numberOfLines} style={[{ color: colors.soil900 }, v, style]}>{children}</Text>
}

export function Screen({ children, dark, scroll = true, style }: { children: ReactNode; dark?: boolean; scroll?: boolean; style?: StyleProp<ViewStyle> }) {
  const online = useOnline()
  const { t } = useI18n()
  const body = <View style={[{ padding: 20, gap: 16 }, style]}>{children}</View>
  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: dark ? colors.soil900 : colors.bg }} edges={['top', 'left', 'right']}>
      {!online && (
        <View accessibilityRole="alert" style={s.offline}><Txt variant="small" style={{ color: colors.white }}>{t.offline}</Txt></View>
      )}
      {scroll ? <ScrollView contentContainerStyle={{ paddingBottom: 40 }} keyboardShouldPersistTaps="handled">{body}</ScrollView> : body}
    </SafeAreaView>
  )
}

export function Button({ title, onPress, variant = 'primary', busy, disabled, icon, style, accessibilityHint }: {
  title: string; onPress: () => void; variant?: 'primary' | 'secondary' | 'ghost' | 'danger'; busy?: boolean; disabled?: boolean
  icon?: ReactNode; style?: StyleProp<ViewStyle>; accessibilityHint?: string
}) {
  const bg = { primary: colors.tomato500, secondary: colors.leaf600, ghost: 'transparent', danger: colors.soil900 }[variant]
  const fg = variant === 'ghost' ? colors.soil900 : colors.white
  return (
    <Pressable accessibilityRole="button" accessibilityLabel={title} accessibilityHint={accessibilityHint}
      accessibilityState={{ disabled: disabled || busy, busy }} disabled={disabled || busy}
      onPress={() => { Haptics.selectionAsync().catch(() => {}); onPress() }}
      style={({ pressed }) => [s.btn, { backgroundColor: bg, opacity: disabled ? 0.45 : pressed ? 0.85 : 1,
        borderWidth: variant === 'ghost' ? 1 : 0, borderColor: colors.stone200 }, style]}>
      {busy ? <ActivityIndicator color={fg} /> : icon}
      <Txt variant="bold" style={{ color: fg, fontSize: 17 }}>{title}</Txt>
    </Pressable>
  )
}

export function Card({ children, style, delay = 0 }: { children: ReactNode; style?: StyleProp<ViewStyle>; delay?: number }) {
  const reduce = useReducedMotion()
  return <Animated.View entering={reduce ? undefined : FadeInDown.delay(delay).duration(350)} style={[s.card, style]}>{children}</Animated.View>
}

export function Chip({ label, selected, onPress, role = 'radio' }: { label: string; selected?: boolean; onPress: () => void; role?: 'radio' | 'button' }) {
  return (
    <Pressable accessibilityRole={role} accessibilityState={role === 'radio' ? { selected } : undefined} onPress={onPress}
      style={[s.chip, selected && { backgroundColor: colors.soil900, borderColor: colors.soil900 }]}>
      <Txt variant="label" style={{ color: selected ? colors.white : colors.soil900 }}>{label}</Txt>
    </Pressable>
  )
}

export function Field({ label, ...props }: TextInputProps & { label: string }) {
  return (
    <View style={{ gap: 6 }}>
      <Txt variant="label">{label}</Txt>
      <TextInput accessibilityLabel={label} placeholderTextColor={colors.stone400} {...props}
        style={[s.input, props.multiline && { minHeight: 96, textAlignVertical: 'top', paddingTop: 12 }, props.style]} />
    </View>
  )
}

export function Loading({ label }: { label?: string }) {
  const { t } = useI18n()
  return <View accessibilityRole="progressbar" style={s.center}><ActivityIndicator size="large" color={colors.leaf600} /><Txt variant="small">{label ?? t.loading}</Txt></View>
}

export function ErrorView({ message, onRetry }: { message: string; onRetry?: () => void }) {
  const { t } = useI18n()
  return (
    <View accessibilityRole="alert" style={s.center}>
      <Txt variant="h2">{message === 'offline' ? t.offlineShort : t.errorTitle}</Txt>
      <Txt variant="small" style={{ textAlign: 'center' }}>{message === 'offline' ? t.offline : message}</Txt>
      {onRetry && <Button title={t.retry} variant="ghost" onPress={onRetry} />}
    </View>
  )
}

export function Empty({ text }: { text: string }) {
  return <View style={[s.center, { paddingVertical: 40 }]}><Txt variant="small" style={{ textAlign: 'center' }}>{text}</Txt></View>
}

/** Radar sweep shown while DARE searches buyers (respects reduced motion). */
export function Radar({ size = 220 }: { size?: number }) {
  const reduce = useReducedMotion()
  const r1 = useSharedValue(0), r2 = useSharedValue(0), r3 = useSharedValue(0)
  const rings = [r1, r2, r3]
  useEffect(() => {
    if (reduce) return
    rings.forEach((r, i) => {
      setTimeout(() => { r.value = withRepeat(withTiming(1, { duration: 2400, easing: Easing.out(Easing.quad) }), -1) }, i * 800)
    })
  }, [reduce]) // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <View style={{ width: size, height: size, alignItems: 'center', justifyContent: 'center' }} accessibilityLabel="searching">
      {rings.map((r, i) => <Ring key={i} v={r} size={size} />)}
      <View style={{ width: 64, height: 64, borderRadius: 32, backgroundColor: colors.tomato500, alignItems: 'center', justifyContent: 'center' }}>
        <Text style={{ fontSize: 30 }}>🍅</Text>
      </View>
    </View>
  )
}
function Ring({ v, size }: { v: { value: number }; size: number }) {
  const st = useAnimatedStyle(() => ({ transform: [{ scale: 0.3 + v.value * 0.7 }], opacity: 1 - v.value }))
  return <Animated.View style={[{ position: 'absolute', width: size, height: size, borderRadius: size / 2, borderWidth: 2, borderColor: colors.leaf500 }, st]} />
}

export function GradeBar({ A, B, C }: { A: number; B: number; C: number }) {
  return (
    <View style={{ flexDirection: 'row', height: 14, borderRadius: 7, overflow: 'hidden' }} accessibilityLabel={`Grade A ${A}%, B ${B}%, C ${C}%`}>
      <View style={{ flex: A || 0.0001, backgroundColor: colors.leaf500 }} />
      <View style={{ flex: B || 0.0001, backgroundColor: colors.sun400 }} />
      <View style={{ flex: C || 0.0001, backgroundColor: colors.tomato500 }} />
    </View>
  )
}

export const s = StyleSheet.create({
  btn: { minHeight: 56, borderRadius: radius.md, paddingHorizontal: 20, flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 10 },
  card: { backgroundColor: colors.white, borderRadius: radius.lg, padding: 18, borderWidth: 1, borderColor: colors.stone200, gap: 10 },
  chip: { minHeight: TOUCH, paddingHorizontal: 16, borderRadius: 999, borderWidth: 1, borderColor: colors.stone200, backgroundColor: colors.white, alignItems: 'center', justifyContent: 'center' },
  input: { minHeight: 52, borderRadius: radius.sm, borderWidth: 1, borderColor: colors.stone200, backgroundColor: colors.white, paddingHorizontal: 14, fontSize: 17, color: colors.soil900 },
  center: { flex: 1, alignItems: 'center', justifyContent: 'center', gap: 12, padding: 24 },
  offline: { backgroundColor: colors.soil700, paddingVertical: 8, paddingHorizontal: 16 },
  row: { flexDirection: 'row', alignItems: 'center', gap: 10 },
})
