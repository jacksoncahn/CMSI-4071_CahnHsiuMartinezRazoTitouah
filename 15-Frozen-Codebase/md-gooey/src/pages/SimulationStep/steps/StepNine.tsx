import { ControlledCombobox } from '@/components/shared/ControlledCombobox'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { STEP_CONFIG } from '@/constants/simulation.constants'
import {
  barostatSchema,
  bondConstraintsSchema,
  mdpDefaults,
  minimizationAlgorithmSchema,
  thermostatSchema
} from '@/lib/backend/schemas/simulation'
import { useSimulation } from '@/hooks/useSimulation'
import { useEffect, useState } from 'react'

type MdpNumericField =
  | 'temperatureK'
  | 'pressureBar'
  | 'nvtLengthPs'
  | 'nptLengthPs'
  | 'productionLengthNs'
  | 'frameIntervalPs'
  | 'timeStepFs'
  | 'minimizationForceTolerance'
  | 'minimizationMaxSteps'
  | 'thermostatTauPs'
  | 'barostatTauPs'
  | 'compressibility'
  | 'energyIntervalPs'
  | 'cutoffNm'

export default function StepNine() {
  const simulation = useSimulation()
  const [showAdvancedSettings, setShowAdvancedSettings] = useState(false)
  const { title, description } = STEP_CONFIG[9]

  useEffect(() => {
    if (simulation.simulationParams.restrainProtein == null) {
      simulation.updateSimulationParam('restrainProtein', false)
    }
  }, [simulation.simulationParams.restrainProtein])

  const inputValue = (value: number | null | undefined, defaultValue: number) =>
    value === undefined ? defaultValue : (value ?? '')

  const updateNumericValue = (key: MdpNumericField, value: string) => {
    const numericValue = value === '' ? null : Number(value)
    simulation.updateSimulationParam(key, numericValue !== null && numericValue < 0 ? 0 : numericValue)
  }

  return (
    <div className="gap-12 flex flex-col items-center w-full py-4">
      <h2 className="text-2xl font-bold mb-2">{title}</h2>
      <p className="text-center">{description}</p>

      <section className="w-full" aria-labelledby="basic-mdp-settings">
        <h3 id="basic-mdp-settings" className="mb-3 text-lg font-semibold">
          Basic settings
        </h3>
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          <div className="flex flex-col gap-2">
            <label htmlFor="temperatureK" className="text-sm font-medium">
              Target temperature (K)
            </label>
            <Input
              id="temperatureK"
              type="number"
              min={200}
              max={500}
              step={1}
              value={inputValue(simulation.simulationParams.temperatureK, mdpDefaults.temperatureK)}
              onChange={event => updateNumericValue('temperatureK', event.currentTarget.value)}
            />
          </div>
          <div className="flex flex-col gap-2">
            <label htmlFor="pressureBar" className="text-sm font-medium">
              Target pressure (bar)
            </label>
            <Input
              id="pressureBar"
              type="number"
              min={0}
              max={1000}
              step={0.1}
              value={inputValue(simulation.simulationParams.pressureBar, mdpDefaults.pressureBar)}
              onChange={event => updateNumericValue('pressureBar', event.currentTarget.value)}
            />
          </div>
          <div className="flex flex-col gap-2">
            <label htmlFor="nvtLengthPs" className="text-sm font-medium">
              NVT duration (ps)
            </label>
            <Input
              id="nvtLengthPs"
              type="number"
              min={0}
              max={10000}
              step={1}
              value={inputValue(simulation.simulationParams.nvtLengthPs, mdpDefaults.nvtLengthPs)}
              onChange={event => updateNumericValue('nvtLengthPs', event.currentTarget.value)}
            />
          </div>
          <div className="flex flex-col gap-2">
            <label htmlFor="nptLengthPs" className="text-sm font-medium">
              NPT duration (ps)
            </label>
            <Input
              id="nptLengthPs"
              type="number"
              min={0}
              max={10000}
              step={1}
              value={inputValue(simulation.simulationParams.nptLengthPs, mdpDefaults.nptLengthPs)}
              onChange={event => updateNumericValue('nptLengthPs', event.currentTarget.value)}
            />
          </div>
          <div className="flex flex-col gap-2">
            <label htmlFor="productionLengthNs" className="text-sm font-medium">
              Production duration (ns)
            </label>
            <Input
              id="productionLengthNs"
              type="number"
              min={0}
              max={100}
              step={0.1}
              value={inputValue(simulation.simulationParams.productionLengthNs, mdpDefaults.productionLengthNs)}
              onChange={event => updateNumericValue('productionLengthNs', event.currentTarget.value)}
            />
          </div>
          <div className="flex flex-col gap-2">
            <label htmlFor="frameIntervalPs" className="text-sm font-medium">
              Frame save interval (ps)
            </label>
            <Input
              id="frameIntervalPs"
              type="number"
              min={1}
              max={1000}
              step={1}
              value={inputValue(simulation.simulationParams.frameIntervalPs, mdpDefaults.frameIntervalPs)}
              onChange={event => updateNumericValue('frameIntervalPs', event.currentTarget.value)}
            />
          </div>
        </div>
      </section>

      <Button
        type="button"
        variant="outline"
        aria-expanded={showAdvancedSettings}
        aria-controls="advanced-mdp-settings"
        onClick={() => setShowAdvancedSettings(current => !current)}
      >
        {showAdvancedSettings ? 'Hide advanced settings' : 'Show advanced settings'}
      </Button>

      <section
        id="advanced-mdp-settings"
        hidden={!showAdvancedSettings}
        className="w-full"
        aria-labelledby="advanced-mdp-settings-title"
      >
        <h3 id="advanced-mdp-settings-title" className="mb-3 text-lg font-semibold">
          Advanced settings
        </h3>
        <div className="mt-4 flex flex-col gap-6">
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            <div className="flex flex-col gap-2">
              <label htmlFor="timeStepFs" className="text-sm font-medium">
                Time step (fs)
              </label>
              <Input
                id="timeStepFs"
                type="number"
                min={0.5}
                max={2}
                step={0.1}
                value={inputValue(simulation.simulationParams.timeStepFs, mdpDefaults.timeStepFs)}
                onChange={event => updateNumericValue('timeStepFs', event.currentTarget.value)}
              />
            </div>
            <div className="flex flex-col gap-2">
              <label htmlFor="minimizationForceTolerance" className="text-sm font-medium">
                Minimization force tolerance
              </label>
              <Input
                id="minimizationForceTolerance"
                type="number"
                min={1}
                max={100000}
                step={1}
                value={inputValue(
                  simulation.simulationParams.minimizationForceTolerance,
                  mdpDefaults.minimizationForceTolerance
                )}
                onChange={event => updateNumericValue('minimizationForceTolerance', event.currentTarget.value)}
              />
            </div>
            <div className="flex flex-col gap-2">
              <label htmlFor="minimizationMaxSteps" className="text-sm font-medium">
                Maximum minimization steps
              </label>
              <Input
                id="minimizationMaxSteps"
                type="number"
                min={1}
                max={1000000}
                step={1}
                value={inputValue(simulation.simulationParams.minimizationMaxSteps, mdpDefaults.minimizationMaxSteps)}
                onChange={event => updateNumericValue('minimizationMaxSteps', event.currentTarget.value)}
              />
            </div>
            <div className="flex flex-col gap-2">
              <label htmlFor="thermostatTauPs" className="text-sm font-medium">
                Thermostat coupling time (ps)
              </label>
              <Input
                id="thermostatTauPs"
                type="number"
                min={0.01}
                max={10}
                step={0.01}
                value={inputValue(simulation.simulationParams.thermostatTauPs, mdpDefaults.thermostatTauPs)}
                onChange={event => updateNumericValue('thermostatTauPs', event.currentTarget.value)}
              />
            </div>
            <div className="flex flex-col gap-2">
              <label htmlFor="barostatTauPs" className="text-sm font-medium">
                Barostat coupling time (ps)
              </label>
              <Input
                id="barostatTauPs"
                type="number"
                min={0.1}
                max={20}
                step={0.1}
                value={inputValue(simulation.simulationParams.barostatTauPs, mdpDefaults.barostatTauPs)}
                onChange={event => updateNumericValue('barostatTauPs', event.currentTarget.value)}
              />
            </div>
            <div className="flex flex-col gap-2">
              <label htmlFor="compressibility" className="text-sm font-medium">
                Compressibility (bar⁻¹)
              </label>
              <Input
                id="compressibility"
                type="number"
                min={0}
                max={0.001}
                step={0.00001}
                value={inputValue(simulation.simulationParams.compressibility, mdpDefaults.compressibility)}
                onChange={event => updateNumericValue('compressibility', event.currentTarget.value)}
              />
            </div>
            <div className="flex flex-col gap-2">
              <label htmlFor="energyIntervalPs" className="text-sm font-medium">
                Log and energy save interval (ps)
              </label>
              <Input
                id="energyIntervalPs"
                type="number"
                min={1}
                max={1000}
                step={1}
                value={inputValue(simulation.simulationParams.energyIntervalPs, mdpDefaults.energyIntervalPs)}
                onChange={event => updateNumericValue('energyIntervalPs', event.currentTarget.value)}
              />
            </div>
            <div className="flex flex-col gap-2">
              <label htmlFor="cutoffNm" className="text-sm font-medium">
                Cutoff override (nm)
              </label>
              <Input
                id="cutoffNm"
                type="number"
                min={0.8}
                max={1.6}
                step={0.1}
                value={simulation.simulationParams.cutoffNm ?? ''}
                onChange={event => updateNumericValue('cutoffNm', event.currentTarget.value)}
              />
            </div>
          </div>

          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            <ControlledCombobox
              label="Bond constraints"
              items={[...bondConstraintsSchema.options]}
              value={simulation.simulationParams.bondConstraints ?? mdpDefaults.bondConstraints}
              onChange={value =>
                simulation.updateSimulationParam('bondConstraints', bondConstraintsSchema.parse(value))
              }
            />
            <ControlledCombobox
              label="Minimization algorithm"
              items={[...minimizationAlgorithmSchema.options]}
              value={simulation.simulationParams.minimizationAlgorithm ?? mdpDefaults.minimizationAlgorithm}
              onChange={value =>
                simulation.updateSimulationParam('minimizationAlgorithm', minimizationAlgorithmSchema.parse(value))
              }
            />
            <ControlledCombobox
              label="Thermostat"
              items={[...thermostatSchema.options]}
              value={simulation.simulationParams.thermostat ?? mdpDefaults.thermostat}
              onChange={value => simulation.updateSimulationParam('thermostat', thermostatSchema.parse(value))}
            />
            <ControlledCombobox
              label="Barostat"
              items={[...barostatSchema.options]}
              value={simulation.simulationParams.barostat ?? mdpDefaults.barostat}
              onChange={value => simulation.updateSimulationParam('barostat', barostatSchema.parse(value))}
            />
          </div>

          <div className="flex items-center gap-3">
            <Checkbox
              id="restrain-protein"
              checked={simulation.simulationParams.restrainProtein ?? mdpDefaults.restrainProtein}
              onCheckedChange={checked => simulation.updateSimulationParam('restrainProtein', checked === true)}
            />
            <label htmlFor="restrain-protein" className="text-sm font-medium">
              Restrain the protein during equilibration
            </label>
          </div>
        </div>
      </section>
    </div>
  )
}
