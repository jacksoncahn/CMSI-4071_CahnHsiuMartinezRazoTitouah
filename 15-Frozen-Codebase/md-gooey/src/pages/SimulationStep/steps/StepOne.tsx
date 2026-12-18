import { useEffect } from 'react'
import { useSimulation } from '@/hooks/useSimulation'
import { STEP_CONFIG } from '@/constants/simulation.constants'
import { ControlledCombobox } from '@/components/shared/ControlledCombobox'
import { gromacsVersionSchema, type GromacsVersion } from '@/lib/backend/schemas/simulation'
import { Field, FieldGroup, FieldLabel } from '@/components/ui/field'
import { Checkbox } from '@/components/ui/checkbox'

export default function StepOne() {
  const simulation = useSimulation()
  const params = simulation.simulationParams

  const { title, description } = STEP_CONFIG[1]

  useEffect(() => {
    if (params.useGpu == null) {
      simulation.updateUseGpu(false)
    }
  }, [params.useGpu])

  return (
    <div className="gap-4 flex flex-col items-center">
      <h2 className="text-2xl font-bold mb-2">{title}</h2>
      <p>{description}</p>
      <ControlledCombobox
        label="Gromacs Version"
        placeholder="version"
        items={gromacsVersionSchema.options}
        value={params.gromacsVersion ?? undefined}
        onChange={value => simulation.updateGromacsVersion(value as GromacsVersion)}
        horizontal={true}
      />

      <FieldGroup className="mt-2 items-center">
        <Field orientation="horizontal" className="justify-center">
          <Checkbox
            id="use-gpu"
            name="use-gpu"
            checked={Boolean(params?.useGpu)}
            onCheckedChange={checked => simulation.updateUseGpu(checked === true)}
          />
          <FieldLabel htmlFor="use-gpu" className="flex-none!">
            Run on GPU (adds -nb gpu to mdrun commands)
          </FieldLabel>
        </Field>
      </FieldGroup>
    </div>
  )
}
