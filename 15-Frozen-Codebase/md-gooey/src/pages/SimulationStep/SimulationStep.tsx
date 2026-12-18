import { useParams, useLocation } from 'react-router'

// Import all step components
import StepZero from './steps/StepZero'
import StepOne from './steps/StepOne'
import StepTwo from './steps/StepTwo'
import StepThree from './steps/StepThree'
import StepFour from './steps/StepFour'
import StepFive from './steps/StepFive'
import StepSix from './steps/StepSix'
import StepSeven from './steps/StepSeven'
import StepEight from './steps/StepEight'
import StepNine from './steps/StepNine'
import StepTen from './steps/StepTen'
import StepEleven from './steps/StepEleven'

/**
 * Array of step components mapped by step number (0-11)
 */
const STEP_COMPONENTS = [
  StepZero,
  StepOne,
  StepTwo,
  StepThree,
  StepFour,
  StepFive,
  StepSix,
  StepSeven,
  StepEight,
  StepNine,
  StepTen,
  StepEleven
]

/**
 * SimulationStep: Main router component for the simulation wizard
 * Routes to the appropriate step component based on the URL parameter
 * Note: Navigation buttons are handled in CreateSimulation parent component
 */
export default function SimulationStep() {
  const { stepNumber } = useParams()

  let currentStep = 0
  
  //check path for 'new' using useLocation
  const location = useLocation()
  const pathname = location.pathname
  if (!pathname.includes('new')) {
    currentStep = Math.floor(Number(stepNumber))
  }

  // Get the appropriate step component
  const StepComponent = STEP_COMPONENTS[currentStep]

  // Handle invalid step
  if (!StepComponent) {
    return <div className="text-center py-8">Invalid step</div>
  }

  return (
    <div className="w-full max-w-3xl px-4">
      <StepComponent />
    </div>
  )
}

//// future - TODO
// const futureStepComponents = {
//   "simulation-name": {component: StepZero, nextStep: "gromacs-version", previousStep: ""},
//   "gromacs-version": {component: StepOne, nextStep: "", previousStep: "simulation-name"},
// }
