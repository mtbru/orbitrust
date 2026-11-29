// The place field of the claim page: places drop down under it while typing, as in a maps app's address field.
// Arrow keys, Enter, Escape and the mouse work; Enter without a highlighted place runs the full search. In the empty
// field the Down key drops down the prepared examples instead, in the same list.
// The list floats above the sheet (fixed, measured from the field), so it never pushes content or makes the
// sheet's rows scroll.
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useEffect, useId, useLayoutEffect, useRef, useState, type CSSProperties, type FormEvent, type KeyboardEvent } from 'react'
import type { ExampleList, GeocodeResult } from '../api/client'
import { useService } from '../approach'
import { fmtDate } from '../format'
import { t } from '../i18n'

/** A place from the search or the suggestions; `osm_id` ("way/53315512") names its outline when the service knows it. */
export type Hit = GeocodeResult['hits'][number] & { osm_id?: string | null }
/** A prepared example: a building whose radar passes are cached, with its stated date. */
export type Example = ExampleList['examples'][number]

const DEBOUNCE_MS = 250
const MIN_CHARS = 3
/** Space kept free below the list, to the window's bottom edge. */
const BOTTOM_GAP = 12

/** "Luisencenter, Luisenplatz 5, Darmstadt" → the name, then the rest. */
function splitLabel(label: string): [string, string] {
  const cut = label.indexOf(', ')
  return cut < 0 ? [label, ''] : [label.slice(0, cut), label.slice(cut + 2)]
}

export function PlaceField(props: {
  searching: boolean
  onSearch: (text: string) => void
  onPick: (hit: Hit) => void
  examples: Example[]
  onExample: (example: Example) => void
}) {
  const { searching, onSearch, onPick, examples, onExample } = props
  const { api, base } = useService()
  const listId = useId()
  const formRef = useRef<HTMLFormElement>(null)
  const [text, setText] = useState('')
  const [query, setQuery] = useState('')
  const [open, setOpen] = useState(false)
  // The list shows the examples (Down in the empty field) until the next key types.
  const [browse, setBrowse] = useState(false)
  const [active, setActive] = useState(-1)
  const [place, setPlace] = useState<CSSProperties | null>(null)

  useEffect(() => {
    const id = setTimeout(() => setQuery(text.trim()), DEBOUNCE_MS)
    return () => clearTimeout(id)
  }, [text])

  // A newer key leaves the older request without observers, and react-query aborts it through the signal.
  const suggest = useQuery({
    queryKey: ['suggest', base, query],
    queryFn: ({ signal }) => api.suggest(query, { signal }),
    enabled: open && query.length >= MIN_CHARS,
    placeholderData: keepPreviousData,
    staleTime: 5 * 60_000,
    retry: false,
  })

  const long = text.trim().length >= MIN_CHARS
  const listed = open && browse && examples.length > 0
  const hits: Hit[] = open && !browse && long && !searching ? (suggest.data?.hits ?? []) : []
  const settled = suggest.isSuccess && !suggest.isFetching && !suggest.isPlaceholderData && query === text.trim()
  const empty = open && !browse && long && !searching && settled && hits.length === 0
  const shown = listed || hits.length > 0 || empty

  // Under the field, as wide as it, no lower than the window's bottom edge; follows scrolling and resizing.
  useLayoutEffect(() => {
    if (!shown) return
    const measure = () => {
      const r = formRef.current?.getBoundingClientRect()
      if (r) setPlace({ top: r.bottom + 4, left: r.left, width: r.width, maxHeight: Math.max(120, innerHeight - r.bottom - 4 - BOTTOM_GAP) })
    }
    measure()
    addEventListener('resize', measure)
    addEventListener('scroll', measure, true)
    return () => {
      removeEventListener('resize', measure)
      removeEventListener('scroll', measure, true)
    }
  }, [shown])

  function edit(value: string) {
    setText(value)
    setActive(-1)
    setOpen(true)
    setBrowse(false)
  }

  function close() {
    setOpen(false)
    setBrowse(false)
    setActive(-1)
  }

  function pick(hit: Hit) {
    setText(hit.label)
    close()
    onPick(hit)
  }

  function pickExample(example: Example) {
    setText('')
    close()
    onExample(example)
  }

  /** The examples list, with its first row highlighted. */
  function browseExamples() {
    setOpen(true)
    setBrowse(true)
    setActive(0)
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    close()
    if (text.trim().length >= MIN_CHARS) onSearch(text.trim())
  }

  function key(event: KeyboardEvent<HTMLInputElement>) {
    const n = listed ? examples.length : hits.length
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault()
      if (!listed && event.key === 'ArrowDown' && text.trim() === '' && examples.length > 0) return browseExamples()
      if (!open) return setOpen(true)
      if (n === 0) return
      // Down from the field goes to the first place, up from the first back to the field.
      setActive((a) => (event.key === 'ArrowDown' ? (a + 1 >= n ? -1 : a + 1) : a < 0 ? n - 1 : a - 1))
    } else if (event.key === 'Enter' && active >= 0 && active < n) {
      event.preventDefault()
      if (listed) pickExample(examples[active])
      else pick(hits[active])
    } else if (event.key === 'Escape' && shown) {
      event.preventDefault() // keeps the text; a second Escape clears the field as usual
      close()
    }
  }

  return (
    <form className="search" ref={formRef} onSubmit={submit} role="search">
      <input
        id="place"
        type="search"
        role="combobox"
        aria-autocomplete="list"
        aria-expanded={shown}
        aria-controls={listId}
        aria-activedescendant={shown && active >= 0 ? `${listId}-${active}` : undefined}
        autoComplete="off"
        value={text}
        onChange={(e) => edit(e.target.value)}
        onFocus={() => setOpen(true)}
        onBlur={close}
        onKeyDown={key}
        placeholder={t('search_placeholder')}
      />
      <button type="submit" aria-label={t('search_button')} disabled={searching}>
        <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true">
          <circle cx="7" cy="7" r="4.6" />
          <path d="M10.6 10.6 14.2 14.2" />
        </svg>
      </button>
      {/* Pressing keeps the focus in the field, so the click lands before the list closes on blur. */}
      <ul
        id={listId}
        role="listbox"
        aria-label={listed ? t('examples_list') : t('suggestions')}
        className="suggest"
        hidden={!shown || place == null}
        style={place ?? undefined}
        onMouseDown={(e) => e.preventDefault()}
      >
        {listed &&
          examples.map((example, i) => {
            const [name, rest] = splitLabel(example.label)
            return (
              <li
                key={example.key}
                id={`${listId}-${i}`}
                role="option"
                aria-selected={i === active}
                className="suggest__item"
                title={example.line}
                onMouseEnter={() => setActive(i)}
                onClick={() => pickExample(example)}
              >
                <span className="suggest__text">
                  <span className="suggest__name">{name}</span>
                  <span className="suggest__rest">{[rest, fmtDate(example.claimed_date)].filter(Boolean).join(' · ')}</span>
                </span>
              </li>
            )
          })}
        {hits.map((hit, i) => {
          const [name, rest] = splitLabel(hit.label)
          return (
            <li
              key={`${hit.osm_id ?? ''}${hit.lat},${hit.lon},${hit.label}`}
              id={`${listId}-${i}`}
              role="option"
              aria-selected={i === active}
              className="suggest__item"
              title={hit.label}
              onMouseEnter={() => setActive(i)}
              onClick={() => pick(hit)}
            >
              <span className="suggest__text">
                <span className="suggest__name">{name}</span>
                {rest && <span className="suggest__rest">{rest}</span>}
              </span>
            </li>
          )
        })}
        {empty && (
          <li className="suggest__none" role="presentation">
            {t('no_suggestions')}
          </li>
        )}
      </ul>
    </form>
  )
}
