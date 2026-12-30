import { useEffect } from 'react'
import { Outlet, createRootRoute } from '@tanstack/react-router'
import { NotFoundPage } from '@/components/error-pages'
import { parseLang, useI18n, type Lang } from '@/lib/i18n'
import '@fontsource-variable/vazirmatn/index.css'
import '@fontsource-variable/archivo/index.css'
import '../styles.css'

export const Route = createRootRoute({
  validateSearch: (search: Record<string, unknown>): { lang?: Lang } =>
    search.lang === undefined ? {} : { lang: parseLang(search.lang) },
  component: RootComponent,
  notFoundComponent: NotFoundPage,
})

function RootComponent() {
  const { lang, dir } = useI18n()
  useEffect(() => {
    document.documentElement.lang = lang
    document.documentElement.dir = dir
  }, [lang, dir])
  return <Outlet />
}
