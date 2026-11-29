// Wording of the claim page, in one place.

const TEXTS = {
  title: 'Check a building',
  lede: 'Find the building, give the date it was damaged, and get a dated record.',
  step_building: 'Building',
  search_placeholder: 'Address or place',
  examples_list: 'Prepared examples',
  search_button: 'Search',
  map_hint: 'Search, or click the building on the map.',
  searching: 'Searching…',
  suggestions: 'Places',
  no_suggestions: 'No places while typing. Press Enter to search.',
  no_hits: 'No place found. Try another spelling, or click the building on the map.',
  loading_building: 'Looking up the building…',
  no_building: 'No building outline here.',
  picked_on_map: 'Building picked on the map',
  change: 'Change',
  excluded_title: 'This building cannot be checked.',
  small_building: 'This building is smaller than about 2,000 m²; the result will be inconclusive.',
  step_date: 'Date',
  date_label: 'Date of damage',
  time_label: 'Time, if known',
  time_title: 'Local time at the building',
  run: 'Run the check',
  running: 'Checking',
  starting: 'starting',
  passes_done: 'radar pass {done} of {total}',
  failed_title: 'The check stopped before it finished.',
  try_again: 'Run it again',
  job_lost: 'The service lost this check; run it again.',
  not_cached_title: 'This building is not in the cache yet.',
  not_example: 'This building is not among the prepared examples.',
  example_not_cached: 'This example is not in the cache yet.',
  to_fetch: '{n} radar passes must be downloaded from the Copernicus data store first. That costs about {units} of our processing units and takes about {time}.',
  seconds: '{n} seconds',
  minutes: '{n} minutes',
  units_left: '{left} of {budget} units are left this month.',
  refused: 'This check is too expensive to run here: {reason}.',
  fetch_and_run: 'Fetch the data and run the check',
  cancel: 'Cancel',
  need_both: 'Choose a building and give the date.',
  need_date: 'Give the date of damage.',
  need_other: 'Choose another building.',
}

export type TextKey = keyof typeof TEXTS

/** The text of `key` with `{name}` placeholders filled in. */
export function t(key: TextKey, values: Record<string, string | number> = {}): string {
  let text: string = TEXTS[key]
  for (const [name, value] of Object.entries(values)) text = text.replace(`{${name}}`, String(value))
  return text
}
