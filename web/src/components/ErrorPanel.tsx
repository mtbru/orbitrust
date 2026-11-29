import { ApiError } from '../api/client'
import { useApproach } from '../approach'

/** A readable message for anything that went wrong at the seam to the service. */
export function ErrorPanel({
  error,
  what,
  onRetry,
}: {
  error: unknown
  what: string
  onRetry?: () => void
}) {
  const { approach } = useApproach()
  let title = `Could not load ${what}.`
  let detail = error instanceof Error ? error.message : String(error)
  if (error instanceof ApiError) {
    if (error.status === 0) {
      title = `The service for “${approach.label}” does not answer.`
      detail = `Nothing came back from ${approach.url} when loading ${what}. Start that service (see web/README.md, “Detection approaches”).`
    } else if (error.status === 404) {
      title = `Not found: ${what}.`
      detail = `The service for “${approach.label}” does not know this id.`
    } else if (error.status === 403) {
      title = 'Refused by a safeguard.'
    } else if (error.status === 422) {
      title = 'The service could not read this input.'
    }
  }
  return (
    <div className="notice notice--problem" role="alert">
      <p className="notice__title">{title}</p>
      <p>{detail}</p>
      {onRetry && (
        <button type="button" className="button" onClick={onRetry}>
          Try again
        </button>
      )}
    </div>
  )
}
