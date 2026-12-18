import { create } from 'zustand'
import { createClient } from '@neondatabase/neon-js'
import { BetterAuthReactAdapter } from '@neondatabase/neon-js/auth/react/adapters'

export const client = createClient({
  auth: {
    url: import.meta.env.VITE_NEON_AUTH_URL,
    adapter: BetterAuthReactAdapter()
  },
  dataApi: {
    url: import.meta.env.VITE_NEON_DATA_API_URL
  }
})

type SessionData = NonNullable<Awaited<ReturnType<typeof client.auth.getSession>>['data']>

export type Session = SessionData['session']
export type User = SessionData['user']

type AuthStore = {
  user: User | null
  session: Session | null

  setUser: (user: User | null) => void
  setSession: (session: Session | null) => void
}

export const useAuthStore = create<AuthStore>(set => ({
  user: null,
  session: null,

  setUser: user => set({ user }),
  setSession: session => set({ session })
}))

export async function signUp(email: string, password: string) {
  try {
    await client.auth.signUp.email({ name: email.split('@')[0] || 'User', email, password })
  } catch (e) {
    alert(e)
  }
}

export async function signIn(email: string, password: string) {
  try {
    await client.auth.signIn.email({ email, password })
  } catch (e) {
    alert(e)
  }
}

// export async function getJwtToken() {
//   const {session} = useAuthStore();
//   if (session != null) {
//     return session.token
//   }
// }

export async function loadSession() {
  const result = await client.auth.getSession()
  if (result.data?.session && result.data?.user) {
    useAuthStore.getState().setSession(result.data.session)
    useAuthStore.getState().setUser(result.data.user)
  }
}

//? Load the session on mount
void loadSession()