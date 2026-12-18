import { Plus } from 'lucide-react'
import { Button } from '../ui/button'
import { ModeToggle } from './mode-toggle'
import { useNavigate } from 'react-router'
import { client, useAuthStore } from '@/services/auth'

export function NavBar({ showButton = true }: { showButton?: boolean }) {
  const navigate = useNavigate()

  const { user, setUser, setSession } = useAuthStore()

  const handleNewSimulation = () => {
    navigate('/simulation/new')
  }

  const signOut = () => {
    client.auth.signOut()
    setUser(null)
    setSession(null)
    navigate('/')
  }

  return (
    <header className="sticky top-0 flex w-full h-16 items-center justify-between border-b bg-background px-4 md:px-6 mb-4">
      <div className="flex gap-8">
        <h1 className="text-xl font-semibold">
          <button
            type="button"
            className="cursor-pointer outline-none focus-visible:underline"
            onClick={() => navigate('/dashboard')}
          >
            MD GOOEY
          </button>
        </h1>
        <Button variant="secondary" onClick={signOut}>
          Sign Out
        </Button>
      </div>

      <h1 className="font-semibold font-sans text-xl">Hello {user?.name}!</h1>

      <div className="space-x-2 flex items-center">
        <ModeToggle />
        {showButton && (
          <Button size="lg" onClick={handleNewSimulation}>
            <Plus />
            new simulation
          </Button>
        )}
      </div>
    </header>
  )
}
