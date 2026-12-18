import { useEffect } from 'react'
import { useSimulation } from '@/hooks/useSimulation'
import { ControlledCombobox } from '@/components/shared/ControlledCombobox'
import { CodeBlock } from '@/components/shared/CodeBlock'
import { generateStepCommand } from '@/utils/gromacs.utils'
import { STEP_CONFIG } from '@/constants/simulation.constants'
import type { EquilibrationOptions } from '@/lib/backend/schemas/simulation'
import { MaxWarnings } from '@/components/simulation/max-warnings'

/**
 * Step Seven: Equilibration
 * Users select the equilibration type (NVT, NPT, or both)
 * Provides guidance on required configuration files for advanced options
 */
export default function StepSeven() {
  const simulation = useSimulation()
  const params = simulation.simulationParams
  const { title, description } = STEP_CONFIG[7]
  const equilibrationType = params?.equilibrationOptions

  // Check if user selected an equilibration type that requires configuration files
  const requiresConfigFiles = equilibrationType === 'nvt' || equilibrationType === 'npt' || equilibrationType === 'both'

  const isEquilibrationWarningEnabled = Boolean(params?.enableMaxEquilibrationWarning)

  useEffect(() => {
    if (params.enableMaxEquilibrationWarning == null) {
      simulation.updateEnableMaxEquilibrationWarning(false)
    }
  }, [params.enableMaxEquilibrationWarning])

  return (
    <div className="gap-4 flex flex-col items-center">
      <h2 className="text-2xl font-bold mb-2">{title}</h2>
      <p>{description}</p>
      <ControlledCombobox
        label="Equilibration Type"
        items={['None', 'NPT', 'NVT', 'Both']}
        placeholder="eg. npt"
        value={equilibrationType ?? undefined}
        onChange={value => simulation.updateEquilibration(value.toLowerCase() as EquilibrationOptions)}
        horizontal
      />

      {/* Conditional warning for NVT/NPT equilibration */}
      {requiresConfigFiles && (
        <p className="text-sm text-muted-foreground mt-2">
          For NVT and/or NPT equilibration, you must have the respective <code>nvt.mdp</code> and/or{' '}
          <code>npt.mdp</code> files in your project directory with the appropriate parameters set. The generated script
          will use those files for equilibration.
        </p>
      )}

      {requiresConfigFiles && (
        <>
          <MaxWarnings
            enabled={isEquilibrationWarningEnabled}
            value={params?.maxEquilibrationWarnings ?? null}
            onEnabledChange={enabled => simulation.updateEnableMaxEquilibrationWarning(enabled)}
            onValueChange={value => simulation.updateMaxEquilibrationWarnings(value)}
          />

          <CodeBlock code={generateStepCommand(7, simulation.simulationParams)} />
        </>
      )}
    </div>
  )
}
