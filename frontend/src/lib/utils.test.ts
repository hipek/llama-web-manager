import { formatSize, modelName, getRecentModels, saveRecentModel } from './utils'

describe('formatSize', () => {
  test('converts bytes to MB', () => {
    expect(formatSize(1048576)).toBe('1 MB')
    expect(formatSize(2097152)).toBe('2 MB')
    expect(formatSize(0)).toBe('0 MB')
  })

  test('truncates fractional MB', () => {
    expect(formatSize(1572864)).toBe('1 MB') // 1.5 MB -> 1
  })
})

describe('modelName', () => {
  test('extracts filename from path', () => {
    expect(modelName('/models/gguf-model.Q4_K_M.gguf')).toBe('gguf-model.Q4_K_M.gguf')
  })

  test('returns input when no slash', () => {
    expect(modelName('simple.gguf')).toBe('simple.gguf')
  })

  test('returns empty string for null', () => {
    expect(modelName(null)).toBe('')
  })
})

describe('getRecentModels', () => {
  beforeEach(() => {
    localStorage.clear()
  })

  test('returns empty list when nothing stored', () => {
    expect(getRecentModels()).toEqual([])
  })

  test('returns parsed list when stored', () => {
    const models = [{ path: '/models/a.gguf', name: 'a.gguf', size: 1024, time: 1 }]
    localStorage.setItem('llama-web-manager-recent', JSON.stringify(models))
    expect(getRecentModels()).toEqual(models)
  })

  test('returns empty list on corrupted JSON', () => {
    localStorage.setItem('llama-web-manager-recent', '{not json')
    expect(getRecentModels()).toEqual([])
  })
})

describe('saveRecentModel', () => {
  beforeEach(() => {
    localStorage.clear()
  })

  test('stores the model', () => {
    saveRecentModel('/models/a.gguf', 'a.gguf', 1024)
    const list = getRecentModels()
    expect(list).toHaveLength(1)
    expect(list[0]).toMatchObject({ path: '/models/a.gguf', name: 'a.gguf', size: 1024 })
  })

  test('moves duplicate path to front instead of duplicating', () => {
    saveRecentModel('/models/a.gguf', 'a.gguf')
    saveRecentModel('/models/b.gguf', 'b.gguf')
    saveRecentModel('/models/a.gguf', 'a.gguf')
    const list = getRecentModels()
    expect(list).toHaveLength(2)
    expect(list[0].path).toBe('/models/a.gguf')
    expect(list[1].path).toBe('/models/b.gguf')
  })

  test('trims list to 3 entries', () => {
    saveRecentModel('/models/a.gguf', 'a.gguf')
    saveRecentModel('/models/b.gguf', 'b.gguf')
    saveRecentModel('/models/c.gguf', 'c.gguf')
    saveRecentModel('/models/d.gguf', 'd.gguf')
    const list = getRecentModels()
    expect(list).toHaveLength(3)
    expect(list.map((m) => m.path)).toEqual([
      '/models/d.gguf',
      '/models/c.gguf',
      '/models/b.gguf',
    ])
  })
})
