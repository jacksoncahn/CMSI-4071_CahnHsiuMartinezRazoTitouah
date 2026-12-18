import { useEffect } from 'react'
import { useSimulation } from '@/hooks/useSimulation'
import { CodeBlock } from '@/components/shared/CodeBlock'
import { generateStepCommand } from '@/utils/gromacs.utils'
import { STEP_CONFIG } from '@/constants/simulation.constants'
import { MaxWarnings } from '@/components/simulation/max-warnings'

/**
 * Step Ten: Production MD
 * Displays the production command and its optional warning limit
 */
export default function StepTen() {
  const simulation = useSimulation()
  const params = simulation.simulationParams
  const { title, description } = STEP_CONFIG[10]

  const isRunWarningEnabled = Boolean(params?.enableRunSimulationWarning)

  useEffect(() => {
    if (params.enableRunSimulationWarning == null) {
      simulation.updateEnableRunSimulationWarning(false)
    }
  }, [params.enableRunSimulationWarning])

  return (
    <div className="gap-4 flex flex-col items-center">
      <h2 className="text-2xl font-bold mb-2">{title}</h2>
      <p>{description}</p>

      <MaxWarnings
        enabled={isRunWarningEnabled}
        value={params?.maxRunSimulationWarnings ?? null}
        onEnabledChange={enabled => {
          simulation.updateEnableRunSimulationWarning(enabled)
        }}
        onValueChange={value => simulation.updateMaxRunSimulationWarnings(value)}
      />
      <CodeBlock code={generateStepCommand(9, simulation.simulationParams)} />
    </div>
  )
}
