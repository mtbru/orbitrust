import { existsSync, readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import react from '@vitejs/plugin-react'
import { defineConfig, type Plugin, type ProxyOptions } from 'vite'

// Detection approaches: each one is a running OrbiTrust service (its own branch,
// scorer or port). approaches.json is shared; approaches.local.json (not in git)
// adds or overrides entries on one laptop. Every approach gets a proxy prefix,
// /via/<id>/api -> <url>/api, so the relative picture URLs in the contracts work
// for each of them, and the app switches between them without a restart.

type Approach = { id: string; label: string; url: string; note?: string }
type ApproachFile = { default?: string; approaches?: Approach[] }

const FILES = ['approaches.json', 'approaches.local.json'].map((name) => fileURLToPath(new URL(name, import.meta.url)))

function loadApproaches(): { list: Approach[]; fallback: string } {
  const byId = new Map<string, Approach>()
  let fallback: string | undefined
  for (const file of FILES) {
    if (!existsSync(file)) continue
    const data = JSON.parse(readFileSync(file, 'utf8')) as ApproachFile
    for (const entry of data.approaches ?? []) {
      if (!/^[a-z0-9][a-z0-9-]*$/.test(entry.id ?? '')) throw new Error(`${file}: id ${JSON.stringify(entry.id)} must be lower-case letters, digits and dashes`)
      if (!/^https?:\/\//.test(entry.url ?? '')) throw new Error(`${file}: approach ${entry.id} needs an http(s) url`)
      byId.set(entry.id, { ...byId.get(entry.id), ...entry, url: entry.url.replace(/\/+$/, '') })
    }
    fallback = data.default ?? fallback
  }
  const list = [...byId.values()]
  if (list.length === 0) throw new Error('approaches.json lists no approach')
  if (!fallback || !byId.has(fallback)) fallback = list[0].id
  // ORBITRUST_API still points the default approach somewhere else for one run.
  if (process.env.ORBITRUST_API) byId.get(fallback)!.url = process.env.ORBITRUST_API.replace(/\/+$/, '')
  return { list, fallback }
}

const { list, fallback } = loadApproaches()

const proxy: Record<string, ProxyOptions> = {
  // Plain /api goes to the default approach, for links made before the switch existed.
  '/api': { target: list.find((a) => a.id === fallback)!.url, changeOrigin: true },
}
for (const approach of list) {
  const prefix = `/via/${approach.id}`
  proxy[`${prefix}/api`] = { target: approach.url, changeOrigin: true, rewrite: (path) => path.slice(prefix.length) }
}

/** Restart the dev server when an approaches file changes, so the switch picks it up. */
function watchApproaches(): Plugin {
  return {
    name: 'orbitrust-approaches',
    configureServer(server) {
      server.watcher.add(FILES)
      const onFile = (file: string) => {
        if (FILES.includes(file)) void server.restart()
      }
      server.watcher.on('add', onFile)
      server.watcher.on('change', onFile)
      server.watcher.on('unlink', onFile)
    },
  }
}

export default defineConfig({
  plugins: [react(), watchApproaches()],
  define: {
    __APPROACHES__: JSON.stringify(list.map(({ id, label, url, note }) => ({ id, label, url, note: note ?? '' }))),
    __DEFAULT_APPROACH__: JSON.stringify(fallback),
  },
  server: { host: true, proxy },
  preview: { host: true, proxy },
})
