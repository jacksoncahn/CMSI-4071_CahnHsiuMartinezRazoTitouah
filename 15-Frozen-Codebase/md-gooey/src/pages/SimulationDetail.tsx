import { NavBar } from '@/components/shared/nav-bar'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import { ChevronLeft, Copy, Download, Pencil } from 'lucide-react'
import { useParams, useNavigate } from 'react-router'
import { useMemo, useState } from 'react'
import { getSimulation, submitSimulation, cancelSimulationRun, stopSimulationRun, acknowledgeRun } from '@/lib/backend/api'
import type { SimulationRecord } from '@/lib/backend/client/mapping'
import { generateBashScriptFromSettings } from '@/utils/gromacs.utils'
import { downloadTextFile } from '@/utils/download.utils'
import { useCopyToClipboard } from '@/hooks/useCopyToClipboard'
import { AppFooter } from '@/components/shared/app-footer'

export default function SimulationDetail() {
  const { id } = useParams()
  if (!id) {
    return <div>No simulation ID found</div>
  }
  return <SimulationDetailContent id={id} key={id} />
}

function SimulationDetailContent({ id }: { id: string}) {
  const navigate = useNavigate()
  const { copied, error: copyError, copy } = useCopyToClipboard()
  const [simulation, setSimulation] = useState<SimulationRecord | null>()


  getSimulation(id)
    .then(setSimulation)
    .catch(error => {
      console.error('Failed to load simulation:', error)
      setSimulation(null)
    })

  const script = useMemo(
    () => (simulation ? generateBashScriptFromSettings(simulation.simName, simulation.simulation_params) : ''),
    [simulation]
  )

  const handleEditSimulation = () => {
    if (!simulation) {
      return
    }
    navigate(`/simulation/edit/${simulation.id}/0`)
  }

  const handleCopyScript = async () => {
    if (!script) {
      return
    }
    await copy(script)
  }

  const handleDownloadBashScript = () => {
    if (!script) {
      return
    }
    const simName = simulation?.simName || 'simulation'
    const filename = `${simName.replace(/\s+/g, '_')}_gromacs.sh`
    downloadTextFile(script, filename)
  }

  const handleSubmitSimulation = async () => {
    if (!simulation) {
      return
    }
    await submitSimulation({ simulationId: simulation.id, expectedVersion: simulation.currentVersion })
    getSimulation(id)
    .then(setSimulation)
    .catch(error => {
      console.error('Failed to load simulation:', error)
      setSimulation(null)
    })
  }
  const handleCancelSimulationRun = async () => {
    if (!simulation || !simulation.latestRunId) {
      return
    }
    await cancelSimulationRun(simulation.latestRunId!)
    getSimulation(id)
    .then(setSimulation)
    .catch(error => {
      console.error('Failed to load simulation:', error)
      setSimulation(null)
    })
  }
  const handleStopSimulationRun = async () => {
    if (!simulation || !simulation.latestRunId) {
      return
    }
    await stopSimulationRun(simulation.latestRunId!)
    getSimulation(id)
    .then(setSimulation)
    .catch(error => {
      console.error('Failed to load simulation:', error)
      setSimulation(null)
    })
  }
  const handleAcknowledgeRun = async () => {
    if (!simulation || !simulation.latestRunId) {
      return
    }
    await acknowledgeRun(simulation.latestRunId)
    getSimulation(id)
    .then(setSimulation)
    .catch(error => {
      console.error('Failed to load simulation:', error)
      setSimulation(null)
    })
  }

  if (!simulation) {
    return (
      <main>
        <NavBar />
        <div className="flex flex-col items-center justify-center p-8">
          <p className="text-lg">
            {simulation === undefined
              ? id
                ? 'Loading simulation...'
                : 'Simulation ID is missing'
              : 'Simulation not found'}
          </p>
          <Button variant="outline" className="mt-4" onClick={() => navigate('/dashboard')}>
            <ChevronLeft />
            Back to Dashboard
          </Button>
        </div>
      </main>
    )
  }

  const params = simulation.simulation_params

  return (
    <main className="py-4">
      <header className="sticky top-0 z-10 bg-background pb-2">
        <NavBar />
        <div className="mb-6 flex w-full items-center justify-between pt-2">
          <Button variant="ghost" onClick={() => navigate('/dashboard')}>
            <ChevronLeft />
            Back
          </Button>
          <Button variant="outline" onClick={handleEditSimulation}>
            <Pencil className="mr-2 h-4 w-4" />
            Edit Simulation
          </Button>
        </div>
      </header>

      <div className="flex flex-col items-start px-[5%]">
        {/* Header */}
        <div className="flex flex-col items-start gap-2 mb-8">
          <div className="flex items-center gap-4">
            <h1 className="text-3xl font-bold">{simulation.simName}</h1>
            <Badge variant={simulation.status === 'finished' ? 'default' : 'secondary'}>{simulation.status}</Badge>
            {simulation.status === 'ready' && <Button variant="default" size="sm" onClick={() => handleSubmitSimulation()}>Submit Simulation</Button>}
            {simulation.status === 'queued' && <Button variant="secondary" size="sm" onClick={() => handleCancelSimulationRun()}>Cancel Simulation Run</Button>}
            {simulation.status === 'running' && <Button variant="destructive" size="sm" onClick={() => handleStopSimulationRun()}>Stop Simulation Run</Button>}
            {simulation.status === 'finished' || simulation.status === 'failed' && <Button variant="default" size="sm" onClick={() => handleAcknowledgeRun()}>Acknowledge Run</Button>}
          </div>
          <p className="text-muted-foreground">Created on {new Date(simulation.created_at).toLocaleString()}</p>
        </div>

        {/* Simulation Configuration */}
        <div className="w-full py-6">
          <h2 className="text-xl font-semibold mb-4 text-center">Simulation Configuration</h2>
          <div className="grid grid-cols-2 gap-4 bg-card rounded-lg p-6 mb-4">
            <div>
              <p className="text-sm text-muted-foreground">Protein ID</p>
              <p className="font-medium">{params?.proteinId || 'N/A'}</p>
            </div>
            <div>
              <p className="text-sm text-muted-foreground">Force Field</p>
              <p className="font-medium">{params?.forceField || 'N/A'}</p>
            </div>
            <div>
              <p className="text-sm text-muted-foreground">Water Model</p>
              <p className="font-medium">{params?.waterModel || 'N/A'}</p>
            </div>
            <div>
              <p className="text-sm text-muted-foreground">Box Type</p>
              <p className="font-medium">{params?.boxType || 'N/A'}</p>
            </div>
            <div>
              <p className="text-sm text-muted-foreground">Box Distance</p>
              <p className="font-medium">{params.boxDistance ? `${params.boxDistance} nm` : 'N/A'}</p>
            </div>
            <div>
              <p className="text-sm text-muted-foreground">Ion Concentration</p>
              <p className="font-medium">{params?.ionConcentration ? `${params.ionConcentration} M` : 'N/A'}</p>
            </div>
            <div>
              <p className="text-sm text-muted-foreground">Positive Ion</p>
              <p className="font-medium">{params?.positiveIon || 'N/A'}</p>
            </div>
            <div>
              <p className="text-sm text-muted-foreground">Negative Ion</p>
              <p className="font-medium">{params?.negativeIon || 'N/A'}</p>
            </div>
            <div>
              <p className="text-sm text-muted-foreground">Solvent Group</p>
              <p className="font-medium">{params.solventGroup || 'N/A'}</p>
            </div>
            <div>
              <p className="text-sm text-muted-foreground">Equilibration</p>
              <p className="font-medium">{params.equilibrationOptions || 'none'}</p>
            </div>
            {params?.verificationParams && (
              <div className="col-span-2 flex flex-col items-center">
                <p className="text-sm text-muted-foreground mb-2 text-center">Verification Parameters</p>
                <div className="flex gap-2 flex-wrap justify-center">
                  {params.verificationParams.temperature && <Badge variant="outline">Temperature</Badge>}
                  {params.verificationParams.pressure && <Badge variant="outline">Pressure</Badge>}
                  {params.verificationParams.system_volume && <Badge variant="outline">System Volume</Badge>}
                </div>
              </div>
            )}
          </div>
        </div>

        {/* GROMACS Script */}
        <div className="w-full">
          <h2 className="text-xl font-semibold mb-4">GROMACS Script</h2>
          <div className="relative flex flex-col gap-2">
            <pre className="bg-card p-4 rounded-lg max-w-full w-full whitespace-pre-wrap wrap-break-word max-h-120 overflow-y-auto text-left border">
              <code className="text-xs">{script}</code>
            </pre>
            <div className="flex gap-2 justify-end">
              <Button size="sm" variant="outline" onClick={handleCopyScript}>
                <Copy className="mr-2 h-4 w-4" />
                {copied ? 'Copied!' : copyError ? 'Failed to copy' : 'Copy Script'}
              </Button>
              <Button size="sm" variant="default" onClick={handleDownloadBashScript}>
                <Download className="mr-2 h-4 w-4" />
                Download .sh
              </Button>
            </div>
          </div>
        </div>
      </div>
      <AppFooter />
    </main>
  )
}
