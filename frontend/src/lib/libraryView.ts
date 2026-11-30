import type { Location } from 'react-router-dom'

export type LibraryView = {
  search: string
  days: number
  order: 'updated' | 'created' | 'name'
}

export function readLibraryView(state: Location['state']): LibraryView {
  const view = state?.libraryView
  return {
    search: typeof view?.search === 'string' ? view.search : '',
    days: view?.days === 7 || view?.days === 30 ? view.days : 0,
    order: view?.order === 'name' || view?.order === 'created' ? view.order : 'updated',
  }
}
