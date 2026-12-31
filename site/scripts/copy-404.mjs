import { copyFile } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'

const index = fileURLToPath(new URL('../dist/index.html', import.meta.url))
const fallback = fileURLToPath(new URL('../dist/404.html', import.meta.url))
await copyFile(index, fallback)
