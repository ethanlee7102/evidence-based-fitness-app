import { QueryClient } from '@tanstack/react-query'

/**
 * One cache for the whole app. Cached data always renders immediately;
 * staleTime only decides whether a screen that opens also refetches quietly
 * in the background. Freshness after edits comes from invalidating keys at
 * each mutation site, not from timers.
 */
export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 30_000,
      gcTime: 30 * 60_000, // keep unused screens' data long enough that moving around never blanks
      retry: 1,
      refetchOnWindowFocus: true,
    },
  },
})
