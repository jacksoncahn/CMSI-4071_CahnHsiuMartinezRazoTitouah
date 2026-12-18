import { Card, CardContent, CardTitle } from '../ui/card'
import { Atom, Circle } from 'lucide-react'
import { Badge } from '../ui/badge'
import { useNavigate } from 'react-router'
import type { JSX } from 'react'
import type { SimulationStatus } from '@/lib/backend/schemas/simulation'

interface SimulationCardProps {
  simulation: {
    id: string
    name: string
    proteinID: string
    status: string
  }
  status: SimulationStatus
}

const badgeMap: Record<SimulationStatus, JSX.Element> = {
  incomplete: (
    <Badge variant="outline">
      <Circle data-icon="inline-start" className="fill-secondary text-muted-foreground" />
      Incomplete
    </Badge>
  ),
  ready: (
    <Badge variant="outline">
      <Circle data-icon="inline-start" className="fill-success text-accent-foreground" />
      Ready
    </Badge>
  ),
  queued: (
    <Badge variant="outline">
      <Circle data-icon="inline-start" className="fill-success text-accent-foreground" />
      Queued
    </Badge>
  ),
  running: (
    <Badge variant="outline">
      <Circle data-icon="inline-start" className="fill-warning text-warning" />
      Running
    </Badge>
  ),
  finished: (
    <Badge variant="outline">
      <Circle data-icon="inline-start" className="fill-success text-success" />
      Finished
    </Badge>
  ),
  failed: (
    <Badge variant="outline">
      <Circle data-icon="inline-start" className="fill-destructive text-destructive" />
      Failed
    </Badge>
  )
}

const defaultBadge: JSX.Element = <Badge variant="outline">Loading...</Badge>

export function SimulationCard({ simulation, status }: SimulationCardProps) {
  
  const navigate = useNavigate()

  const getStatusBadge = () => badgeMap[status] ?? defaultBadge

  const handleClick = () => {
    navigate(`/simulation/${simulation.id}`)
  }

  return (
    <Card
      className="cursor-pointer w-full p-5 focus-visible:outline-2 focus-visible:outline-ring"
      role="button"
      tabIndex={0}
      onClick={handleClick}
      onKeyDown={e => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault()
          handleClick()
        }
      }}
    >
      {/* TODO: could add picture representation of sim */}
      <CardTitle className="truncate text-xl text-left mb-0.5">{simulation.name}</CardTitle>
      <CardContent className="p-0">
        <div className="flex flex-col gap-2 items-start">
          <div className="flex flex-row gap-3 items-center text-sm">
            <Atom className="size-5" />
            <p className="text-sm">{simulation.proteinID}</p>
          </div>
          {getStatusBadge()}
        </div>
      </CardContent>
    </Card>
  )
}
