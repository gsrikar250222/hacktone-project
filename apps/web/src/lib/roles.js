// Where each signed-in role lands. Used by the navbar, the sign-in page and /app.
export const FPO_ROLES = ['fpo_admin', 'fpo_staff']

export function homeFor(user) {
  if (!user) return '/login'
  if (user.role === 'super_admin') return '/admin'
  if (FPO_ROLES.includes(user.role)) return '/dashboard'
  if (user.role === 'farmer') return '/farmer'
  if (user.role === 'buyer') return '/buyer'
  if (user.role === 'transporter') return '/transporter'
  return '/login' // no role yet: the sign-in page asks who they are
}
