import { createDataApiClient } from './client/data-api'

export const backend = createDataApiClient({
  idleMs: 4 * 60 * 1000,
  warmUpBackoffMs: [200, 400, 800, 1600, 3200],
  retryBackoffMs: [300, 800, 1500]
})

export { DataApiError } from './client/data-api'
export type { SimulationRecord, SimulationVersionRecord } from './client/mapping'
