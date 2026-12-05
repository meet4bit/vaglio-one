import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from './api'
import type { Catalog, Me, Person } from './types'

export const useMe = () => useQuery({ queryKey: ['me'], queryFn: () => api.get<Me>('/v1/me'), staleTime: 60_000 })

export const usePeople = () =>
  useQuery({ queryKey: ['people'], queryFn: () => api.get<Person[]>('/v1/people'), staleTime: 300_000 })

export const useCatalog = () =>
  useQuery({ queryKey: ['catalog'], queryFn: () => api.get<Catalog>('/v1/catalog'), staleTime: Infinity })

/** Mutacja, która po sukcesie odświeża wszystkie dane (proste i bezpieczne dla spójności liczników). */
export function useAction<TArgs, TRes = unknown>(fn: (args: TArgs) => Promise<TRes>) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: fn,
    onSuccess: () => qc.invalidateQueries(),
  })
}
