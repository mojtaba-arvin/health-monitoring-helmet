import { copyFile } from 'node:fs/promises'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const here = dirname(fileURLToPath(import.meta.url))
const index = resolve(here, '../dist/index.html')
const fallback = resolve(here, '../dist/404.html')
await copyFile(index, fallback)
