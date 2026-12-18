import { client } from '@/services/auth'

/**
 * DataApiClientOptions is a type used for the arguments of createDataApiClient
 *
 * **idleMs**: how long the database takes to go idle  
 *
 * **warmUpBackoffMs**: the different lengths of time the client waits until checking if the database has spun up to check (and potentially ping) it for a warmup; goes through the array of durations
 *
 * **retryBackoffMs**: the different lengths of time the client waits before retrying a request; goes through the array of durations
 *
 * **sleep**: executes a mock request for a specific amount of milliseconds (the client will use warmUpBackOffMs and retryBackOffMs for that)
 *
 * **now**: gets the current time
 */
export type DataApiClientOptions = {
  idleMs?: number
  warmUpBackoffMs?: number[]
  retryBackoffMs?: number[]
  sleep?: (ms: number) => Promise<void>
  now?: () => number
}

export type SimulationSettings = Record<string, unknown>

//backend save result
export type SaveResult = { id: string; version: number; is_complete: boolean }

export type SubmitSimulationResult = { id: string; run_id: number; version: number; status: string }

export type CancelSimulationRunResult = { run_id: string; status: 'cancelled' }

export type StopSimulationRunResult = { run_id: string; status: 'running'; stop_requested: true }

export type AcknowledgeRunResult = { run_id: string; status: 'finished' | 'failed'; acknowledged: true }

/**
 * DataApiClient types the data api client singleton, through which the frontend interacts with the database
 *
 * **request**: is a generic method for rpc data-api requests
 *
 * **currentUserId()**: fetches the current user's id
 *
 * **listSimulations()**: fetches the current user's simulations saved in the database
 *
 * **getSimulation()**: fetches a single simulation by id
 *
 * **listVersions()**: fetches all simulation versions of a simulation by id
 *
 * **createSimulation()**: takes a name, and an optional settings and script generator version to create a new simulation in the database
 *
 * **updateSimulation()**: takes an id, expected version, changes, and script generator version to update a simulation in the database
 */
export type DataApiClient = {
  request<T>(method: string, path: string, body?: unknown): Promise<T>
  currentUserId(): Promise<string>
  listSimulations<T = Record<string, unknown>>(): Promise<T[]>
  getSimulation<T = Record<string, unknown>>(id: string): Promise<T | null>
  listVersions<T = Record<string, unknown>>(simulationId: string): Promise<T[]>
  createSimulation(input: {
    simName: string
    settings?: SimulationSettings
    scriptGeneratorVersion?: string
  }): Promise<SaveResult>
  updateSimulation(input: {
    simulationId: string
    expectedVersion: number
    changes: SimulationSettings
    scriptGeneratorVersion?: string
  }): Promise<SaveResult>
  submitSimulation(input: {
    simulationId: string
    expectedVersion: number
  }): Promise<SubmitSimulationResult>
  cancelSimulationRun(input: { runId: string }): Promise<CancelSimulationRunResult>
  stopSimulationRun(input: { runId: string }): Promise<StopSimulationRunResult>
  acknowledgeRun(input: { runId: string }): Promise<AcknowledgeRunResult>
}

export class DataApiError extends Error {
  readonly status: number
  readonly code: string | null
  readonly body: unknown

  constructor(status: number, code: string | null, message: string, body: unknown) {
    super(message)
    this.name = 'DataApiError'
    this.status = status
    this.code = code
    this.body = body
  }
}

type DataApiResponse = {
  data: unknown
  error: unknown
  status: number
}

function getErrorDetails(error: unknown, status: number) {
  if (error && typeof error === 'object') {
    const details = error as Record<string, unknown>
    return {
      code: typeof details.code === 'string' ? details.code : null,
      message: typeof details.message === 'string' ? details.message : `HTTP ${status}`
    }
  }

  return { code: null, message: `HTTP ${status}` }
}

export function isColdStartError(error: unknown): boolean {
  if (!(error instanceof DataApiError)) {
    return false
  }
  if (error.status === 403) {
    return error.message === 'Sign-in required'
  }
  if (error.status === 404) {
    return error.code === 'PGRST202' || error.code === 'PGRST205'
  }
  return false
}

/**
 * createDataApiClient builds a **DataApiClient**, complete with warm up and cold start retries
 *
 * @param options - {@link DataApiClientOptions}
 * @returns A {@link DataApiClient} object.
 */
export function createDataApiClient(options: DataApiClientOptions = {}): DataApiClient {
  const idleMs = options.idleMs ?? 4 * 60 * 1000
  const warmUpBackoffMs = options.warmUpBackoffMs ?? [200, 400, 800, 1600, 3200]
  const retryBackoffMs = options.retryBackoffMs ?? [300, 800, 1500]
  const sleep = options.sleep ?? ((ms: number) => new Promise<void>(resolve => setTimeout(resolve, ms)))
  const now = options.now ?? Date.now
  let lastSuccessAt: number | null = null
  let warmUp: Promise<void> | null = null

  async function send<T>(operation: () => PromiseLike<DataApiResponse>): Promise<T> {
    const response = await operation()
    if (response.error) {
      const details = getErrorDetails(response.error, response.status)
      throw new DataApiError(response.status, details.code, details.message, response.error)
    }
    lastSuccessAt = now()
    return response.data as T
  }

  async function execute<T>(method: string, path: string, body?: unknown): Promise<T> {
    const url = new URL(path, 'http://neon-data-api.local')
    const rpcName = url.pathname.match(/^\/rpc\/([^/]+)$/)?.[1]

    if (rpcName) {
      if (method !== 'GET' && method !== 'POST') {
        throw new Error(`Unsupported RPC method: ${method}`)
      }

      const args = method === 'POST' && body && typeof body === 'object' ? (body as Record<string, unknown>) : {}
      return send<T>(() => client.rpc(decodeURIComponent(rpcName), args))
    }

    if (method !== 'GET') {
      throw new Error(`Unsupported Data API method: ${method} ${path}`)
    }

    const table = decodeURIComponent(url.pathname.slice(1))
    if (!table || table.includes('/')) {
      throw new Error(`Unsupported Data API path: ${path}`)
    }

    const queryParams = url.searchParams
    let query = client.from(table).select(queryParams.get('select') ?? '*')

    for (const [column, expression] of queryParams.entries()) {
      if (column === 'select' || column === 'order') {
        continue
      }
      const [operator, ...valueParts] = expression.split('.')
      if (operator !== 'eq' || valueParts.length === 0) {
        throw new Error(`Unsupported Data API filter: ${column}=${expression}`)
      }
      query = query.eq(column, valueParts.join('.'))
    }

    const order = queryParams.get('order')
    if (order) {
      const [column, direction] = order.split('.')
      if (!column || (direction !== 'asc' && direction !== 'desc')) {
        throw new Error(`Unsupported Data API ordering: ${order}`)
      }
      query = query.order(column, { ascending: direction === 'asc' })
    }

    return send<T>(() => query)
  }

  async function runWarmUp(): Promise<void> {
    for (let attempt = 0; ; attempt += 1) {
      try {
        await execute<string>('GET', '/rpc/current_user_id')
        return
      } catch (error) {
        if (!isColdStartError(error) || attempt >= warmUpBackoffMs.length) {
          throw error
        }
        await sleep(warmUpBackoffMs[attempt])
      }
    }
  }

  async function ready(): Promise<void> {
    if (lastSuccessAt !== null && now() - lastSuccessAt < idleMs) {
      return
    }

    if (!warmUp) {
      warmUp = runWarmUp().finally(() => {
        warmUp = null
      })
    }

    await warmUp
  }

  async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
    try {
      await ready()

      for (let attempt = 0; ; attempt += 1) {
        try {
          return await execute<T>(method, path, body)
        } catch (error) {
          if (!isColdStartError(error) || attempt >= retryBackoffMs.length) {
            throw error
          }
          await sleep(retryBackoffMs[attempt])
        }
      }
    } catch (error) {
      let userId: string | null = null
      let sessionId: string | null = null

      try {
        const { data, error: sessionError } = await client.auth.getSession()
        if (sessionError) {
          console.error('Unable to read auth session while logging Data API failure:', sessionError)
        } else {
          userId = data?.user?.id ?? null
          sessionId = data?.session?.id ?? null
        }
      } catch (sessionError) {
        console.error('Unable to read auth session while logging Data API failure:', sessionError)
      }

      console.error('Data API operation failed:', {
        method,
        path,
        body,
        userId,
        sessionId,
        error
      })
      throw error
    }
  }

  return {
    request,
    currentUserId: () => request<string>('GET', '/rpc/current_user_id'),

    //TODO: confirm with Marcus that this is okay
    listSimulations: () => request('GET', '/simulations?select=*&order=updated_at.desc'),
    getSimulation: async <T>(id: string) => {
      const rows = await request<T[]>('GET', `/simulations?select=*&id=eq.${encodeURIComponent(id)}`)
      return rows[0] ?? null
    },
    listVersions: simulationId =>
      request(
        'GET',
        `/simulation_versions?select=*&simulation_id=eq.${encodeURIComponent(simulationId)}&order=version_number.desc`
      ),
    createSimulation: input =>
      request<SaveResult>('POST', '/rpc/create_simulation', {
        sim_name: input.simName,
        settings: input.settings ?? {},
        script_generator_version: input.scriptGeneratorVersion ?? null
      }),
    updateSimulation: input =>
      request<SaveResult>('POST', '/rpc/update_simulation', {
        simulation_id: input.simulationId,
        expected_version: input.expectedVersion,
        changes: input.changes,
        script_generator_version: input.scriptGeneratorVersion ?? null
      }),
    submitSimulation: input =>
      request<SubmitSimulationResult>('POST', '/rpc/submit_simulation', {
        simulation_id: input.simulationId,
        expected_version: input.expectedVersion
      }),
    cancelSimulationRun: input =>
      request<CancelSimulationRunResult>('POST', '/rpc/cancel_simulation_run', {
        run_id: input.runId
      }),
    stopSimulationRun: input =>
      request<StopSimulationRunResult>('POST', '/rpc/stop_simulation_run', {
        run_id: input.runId
      }),
    acknowledgeRun: input =>
      request<AcknowledgeRunResult>('POST', '/rpc/acknowledge_run', {
        run_id: input.runId
      })
  }
}
