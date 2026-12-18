import { useLocation, useNavigate } from 'react-router'
import { useSimulation } from '@/hooks/useSimulation'
import { validateStep } from '@/utils/simulation.utils'

/**
 * Custom hook for managing SimulationStep logic
 * Handles navigation, validation, and step transitions
 */
export const useSimulationLogic = (
  currentStep: number,
  totalSteps: number,
  navigate: ReturnType<typeof useNavigate>
) => {
  const simulation = useSimulation()
  const { pathname } = useLocation()

  /**
   * Validates the current step has all required fields filled
   */
  const isCurrentStepValid = (): boolean => {
    return validateStep(currentStep, simulation.simName, simulation.simulationParams)
  }

  /**
   * Navigate to next step or complete simulation
   */
  const handleNext = async () => {
    if (!isCurrentStepValid()) {
      return
    }

    try {
      if (currentStep === 0 && !simulation.previousSnapshot.id) {
        const result = await simulation.createSimulation()

        // Leave edit/:id/0 behind the current page so Back returns to the name step.
        if (pathname.includes('new')) {
          navigate(`/simulation/edit/${result.id}/1`, { replace: true })
          return
        }
      } else {
        await simulation.updateSimulation()
      }

      if (currentStep < totalSteps - 1) {
        navigate(`${pathname.replace(/\/[^/]+$/, '')}/${currentStep + 1}`)
      } else {
        simulation.completeSimulation()
        navigate('/dashboard')
      }
    } catch (error) {
      const saveError = error instanceof Error ? error.message : 'Failed to save the simulation. Please try again.'
      alert(saveError)
    }
  }

  /**
   * Navigate to previous step
   */
  const handlePrevious = () => {
    if (currentStep > 0) {
      navigate(`${pathname.replace(/\/[^/]+$/, '')}/${currentStep - 1}`)
    }
  }

  return {
    isCurrentStepValid,
    handleNext,
    handlePrevious
  }
}
