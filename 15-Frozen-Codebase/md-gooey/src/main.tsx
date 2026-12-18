import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.tsx'
import { ThemeProvider } from '@/components/theme-provider.tsx'
// import { createHashRouter } from 'react-router'
import { createBrowserRouter } from 'react-router'
import { RouterProvider } from 'react-router/dom'
import CreateSimulation from './pages/CreateSimulation.tsx'
import Dashboard from './pages/Dashboard.tsx'
import Home from './pages/Home.tsx'
import SimulationDetail from './pages/SimulationDetail.tsx'
import NotFound from './pages/NotFound.tsx'
import SimulationStep from './pages/SimulationStep/SimulationStep.tsx'

const router = createBrowserRouter(
  [
    {
      path: '/',
      Component: App,
      children: [
        { index: true, Component: Home },
        { path: 'dashboard', Component: Dashboard },
        {
          //SimulationStep internally handles when route == 'simulation/new'
          path: 'simulation/new',
          Component: CreateSimulation,
          children: [{ index: true, Component: SimulationStep }]
        },
        { path: 'simulation/:id', Component: SimulationDetail },
        {
          path: 'simulation/edit/:id',
          Component: CreateSimulation,
          children: [{ path: ':stepNumber', Component: SimulationStep }]
        },
        { path: '*', Component: NotFound }
      ]
    }
    //create base name which is required for browser router
  ],
  { basename: '/md-gooey/dev' }
)

// const router = createHashRouter([
//   {
//     path: '/',
//     Component: App,
//     children: [
//       { index: true, Component: Home },
//       { path: 'dashboard', Component: Dashboard },
//       {
//         path: 'simulation/new',
//         Component: CreateSimulation,
//         children: [{ path: ':stepNumber', Component: SimulationStep }]
//       },
//       { path: 'simulation/:id', Component: SimulationDetail },
//       { path: '*', Component: NotFound }
//     ]
//   }
// ])

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <ThemeProvider defaultTheme="dark" storageKey="vite-ui-theme">
      <RouterProvider router={router} />
    </ThemeProvider>
  </StrictMode>
)
