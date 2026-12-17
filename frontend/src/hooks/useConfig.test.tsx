import { act } from 'react'
import { createRoot } from 'react-dom/client'

import { useConfig } from './useConfig'
import type { ServerConfig } from '@/types'

global.IS_REACT_ACT_ENVIRONMENT = true

const CONFIG: ServerConfig = {
  server_port: 11434,
  server_host: '0.0.0.0',
  models_dir: '/models',
  llamacpp_params: {
    context_size: 8000,
    threads: 4,
    temp: 0.2,
    top_p: 0.9,
    top_k: 10,
    min_p: 0.05,
    embeddings: true,
    jinja: true,
    n_cpu_moe: 0,
    reasoning_budget: 8192,
    reasoning_budget_message: '',
  },
}

function renderUseConfig() {
  const result = { current: undefined as unknown as ReturnType<typeof useConfig> }
  function TestComponent() {
    result.current = useConfig()
    return null
  }
  const container = document.createElement('div')
  document.body.appendChild(container)
  const root = createRoot(container)
  act(() => {
    root.render(<TestComponent />)
  })
  return {
    result,
    unmount: () => {
      act(() => root.unmount())
      container.remove()
    },
  }
}

describe('useConfig', () => {
  beforeEach(() => {
    global.fetch = jest.fn().mockResolvedValue({
      ok: true,
      json: async () => CONFIG,
    }) as unknown as typeof fetch
  })

  afterEach(() => {
    jest.restoreAllMocks()
  })

  test('loads config on mount', async () => {
    const { result, unmount } = renderUseConfig()
    await act(async () => {})
    expect(result.current.loading).toBe(false)
    expect(result.current.config).toEqual(CONFIG)
    expect(result.current.error).toBeNull()
    expect(global.fetch).toHaveBeenCalledWith('/api/config', undefined)
    unmount()
  })

  test('sets error when fetch fails', async () => {
    global.fetch = jest.fn().mockResolvedValue({ ok: false, status: 500 }) as unknown as typeof fetch
    const { result, unmount } = renderUseConfig()
    await act(async () => {})
    expect(result.current.loading).toBe(false)
    expect(result.current.config).toBeNull()
    expect(result.current.error).toBe('API error: 500')
    unmount()
  })
})