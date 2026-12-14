import { Loading } from '../shared/components'

/** Full-height spinner shown by route guards while auth or profile loads. */
export function RouteLoading() {
  return (
    <div className="min-h-[60vh] flex items-center justify-center">
      <Loading />
    </div>
  )
}
