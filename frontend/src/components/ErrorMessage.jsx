import { AlertTriangle, RotateCcw } from 'lucide-react'

export default function ErrorMessage({ message, onRetry }) {
  if (!message) return null
  return (
    <div className="alert alert-error" role="alert">
      <AlertTriangle size={20} />
      <div className="alert-body">
        <strong>Something went wrong</strong>
        <p>{message}</p>
      </div>
      {onRetry && (
        <button type="button" className="btn btn-outline" onClick={onRetry}>
          <RotateCcw size={16} /> Retry
        </button>
      )}
    </div>
  )
}
