import { useState, useEffect, useCallback } from 'react'
import { fetchConfig } from '@/lib/api-client'
import type { ServerConfig } from '@/types'

export function useConfig() {
  const [config, setConfig] = useState<ServerConfig | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(async () => {
    try {
      const data = await fetchConfig()
      setConfig(data)
      setError(null)
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'Failed to load config')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    load()
  }, [load])

  return { config, loading, error, refresh: load }
}
