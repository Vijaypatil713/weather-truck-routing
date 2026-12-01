
import { useEffect, useRef, useState } from 'react'
import { Loader2, MapPin } from 'lucide-react'
import useDebounce from '../hooks/useDebounce'
import { getErrorMessage, searchPlaces } from '../services/api'

export default function LocationInput({
  id,
  label,
  place,
  onPlaceChange,
  error,
}) {
  const [text, setText] = useState(place?.name ?? '')
  const [results, setResults] = useState([])
  const [open, setOpen] = useState(false)
  const [loading, setLoading] = useState(false)
  const [searchError, setSearchError] = useState('')

  const wrapperRef = useRef(null)
  const chosenName = useRef(place?.name ?? '')
  const debounced = useDebounce(text, 500)

  // Search locations after typing pauses.
  useEffect(() => {
    const query = debounced.trim()

    if (query.length < 3 || query === chosenName.current) {
      setResults([])
      setOpen(false)
      setLoading(false)
      return
    }

    let cancelled = false

    setLoading(true)
    setSearchError('')
    setResults([])
    setOpen(false)

    searchPlaces(query)
      .then((found) => {
        if (cancelled) return

        setResults(found)
        setOpen(found.length > 0)
      })
      .catch((err) => {
        if (!cancelled) {
          setSearchError(getErrorMessage(err))
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })

    return () => {
      cancelled = true
    }
  }, [debounced])

  // Close suggestions when clicking outside.
  useEffect(() => {
    const onClick = (event) => {
      if (
        wrapperRef.current &&
        !wrapperRef.current.contains(event.target)
      ) {
        setOpen(false)
      }
    }

    document.addEventListener('mousedown', onClick)

    return () => {
      document.removeEventListener('mousedown', onClick)
    }
  }, [])

  // Clear old selections and suggestions immediately when typing.
  const handleChange = (event) => {
    const value = event.target.value

    setText(value)
    setResults([])
    setOpen(false)
    setSearchError('')
    chosenName.current = ''

    if (place) onPlaceChange(null)
  }

  // Save only the newly selected suggestion.
  const choose = (option) => {
    chosenName.current = option.name

    setText(option.name)
    setOpen(false)
    setResults([])

    onPlaceChange(option)
  }

  return (
    <div className="field" ref={wrapperRef}>
      <label htmlFor={id}>{label}</label>

      <div className="input-icon-wrap">
        <MapPin size={16} className="input-icon" />

        <input
          id={id}
          type="text"
          autoComplete="off"
          placeholder="City, address or place name"
          value={text}
          onChange={handleChange}
          onFocus={() => {
            if (results.length > 0 && !loading) setOpen(true)
          }}
          aria-invalid={Boolean(error)}
          aria-autocomplete="list"
        />

        {loading && <Loader2 size={16} className="input-spin" />}
      </div>

      {place && (
        <span className="field-hint">
          ✓ {place.name}
          ({place.latitude.toFixed(4)}, {place.longitude.toFixed(4)})
        </span>
      )}

      {searchError && (
        <span className="field-error">{searchError}</span>
      )}

      {error && (
        <span className="field-error">{error}</span>
      )}

      {open && results.length > 0 && (
        <ul className="suggestions" role="listbox">
          {results.map((option) => (
            <li
              key={`${option.latitude},${option.longitude},${option.name}`}
            >
              <button
                type="button"
                role="option"
                onClick={() => choose(option)}
              >
                {option.name}
              </button>
            </li>
          ))}
        </ul>
      )}

      {open && !loading && results.length === 0 && text.trim().length >= 3 && !place && (
        <div className="suggestions suggestions-empty">
          No places found.
        </div>
      )}
    </div>
  )
}
