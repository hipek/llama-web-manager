import { act } from 'react'
import { createRoot } from 'react-dom/client'

import { useModels } from './useModels'
import type { ModelFile } from '@/types'

global.IS_REACT_ACT_ENVIRONMENT = true

const MODELS: ModelFile[] = [
  { name: 'a.gguf', path: '/models/a.gguf', size: 1024 },
  { name: 'b.gguf', path: '/models/b.gguf', size: 2048 },
]

function mockFetchResponse(data: unknown) {
  return jest.fn().mockResolvedValue({
    ok: true,
    json: async () => data,
  })
}

function renderUseModels() {
  const result = { current: undefined as unknown as ReturnType<typeof useModels> }
  function TestComponent() {
    result.current = useModels()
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

describe('useModels', () => {
  let fetchMock: jest.Mock

  beforeEach(() => {
    fetchMock = mockFetchResponse(MODELS)
    global.fetch = fetchMock as unknown as typeof fetch
  })

  afterEach(() => {
    jest.restoreAllMocks()
  })

  test('loads models on mount', async () => {
    const { result, unmount } = renderUseModels()
    await act(async () => {})
    expect(result.current.loading).toBe(false)
    expect(result.current.models).toEqual(MODELS)
    expect(result.current.error).toBeNull()
    expect(fetchMock).toHaveBeenCalledWith('/api/models', undefined)
    unmount()
  })

  test('sets error when fetch fails', async () => {
    global.fetch = jest.fn().mockResolvedValue({ ok: false, status: 500 }) as unknown as typeof fetch
    const { result, unmount } = renderUseModels()
    await act(async () => {})
    expect(result.current.loading).toBe(false)
    expect(result.current.models).toEqual([])
    expect(result.current.error).toBe('API error: 500')
    unmount()
  })

  test('refresh re-fetches and updates models', async () => {
    const { result, unmount } = renderUseModels()
    await act(async () => {})
    expect(result.current.models).toEqual(MODELS)

    const updated: ModelFile[] = [{ name: 'c.gguf', path: '/models/c.gguf', size: 4096 }]
    fetchMock.mockResolvedValue({ ok: true, json: async () => updated })
    await act(async () => {
      result.current.refresh()
    })
    expect(result.current.models).toEqual(updated)
    expect(fetchMock).toHaveBeenCalledTimes(2)
    unmount()
  })
})