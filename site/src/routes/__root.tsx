import { Outlet, createRootRoute } from '@tanstack/react-router'
import { NotFoundPage } from '@/components/error-pages'
import '../styles.css'

export const Route = createRootRoute({ component: () => <Outlet />, notFoundComponent: NotFoundPage })
