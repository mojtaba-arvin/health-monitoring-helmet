import { Route as rootRoute } from './routes/__root'
import { Route as indexRouteImport } from './routes/index'
import { Route as demoRouteImport } from './routes/demo'

const IndexRoute = indexRouteImport.update({ id: '/', path: '/', getParentRoute: () => rootRoute } as any)
const DemoRoute = demoRouteImport.update({ id: '/demo', path: '/demo', getParentRoute: () => rootRoute } as any)

export interface FileRoutesByFullPath { '/': typeof IndexRoute; '/demo': typeof DemoRoute }
export interface FileRoutesByTo { '/': typeof IndexRoute; '/demo': typeof DemoRoute }
export interface FileRoutesById { '__root__': typeof rootRoute; '/': typeof IndexRoute; '/demo': typeof DemoRoute }
export interface FileRouteTypes { fileRoutesByFullPath: FileRoutesByFullPath; fileRoutesByTo: FileRoutesByTo; fileRoutesById: FileRoutesById }

declare module '@tanstack/react-router' {
  interface FileRoutesByPath {
    '/': { id: '/'; path: '/'; fullPath: '/'; preLoaderRoute: typeof indexRouteImport; parentRoute: typeof rootRoute }
    '/demo': { id: '/demo'; path: '/demo'; fullPath: '/demo'; preLoaderRoute: typeof demoRouteImport; parentRoute: typeof rootRoute }
  }
}

export const routeTree = rootRoute._addFileChildren({ IndexRoute, DemoRoute })
