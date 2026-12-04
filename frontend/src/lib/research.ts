import { ApiError } from './api'
import { api, withAccess } from './session'

export type DocumentStatus = 'queued' | 'processing' | 'ready' | 'failed'
export type ResearchDocument = {
  id: string
  filename: string
  title: string
  author: string | null
  page_count: number | null
  chunk_count: number
  size_bytes: number
  status: DocumentStatus
  error_code: string | null
  can_retry: boolean
}

export type Source = {
  document_id: string
  chunk_id: string
  title: string
  page: number
  excerpt: string
}

export type Citation = Source & { reference: number }
export type ResearchAnswer = {
  status: 'answered' | 'partially_answered' | 'insufficient_evidence' | 'conflicting_evidence'
  answer: string
  citations: Citation[]
  missing?: string | null
}

const projectPath = (project: string) => '/projects/' + project
const libraryPath = (project: string) => projectPath(project) + '/documents'
const documentPath = (project: string, document: string) => libraryPath(project) + '/' + document

export const listDocuments = (project: string) => api<ResearchDocument[]>(libraryPath(project))
export const deleteDocument = (project: string, document: string) =>
  api<void>(documentPath(project, document), 'DELETE')
export const retryDocument = (project: string, document: string) =>
  api<ResearchDocument>(documentPath(project, document) + '/retry', 'POST')
export const askResearch = (project: string, question: string) =>
  api<ResearchAnswer>(projectPath(project) + '/research/ask', 'POST', { question })
export const inspectSource = (project: string, source: Source) =>
  api<Source>(documentPath(project, source.document_id) + '/sources/' + source.chunk_id)

export function uploadDocument(project: string, file: File, progress: (value: number) => void) {
  return withAccess<{ document: ResearchDocument; duplicate: boolean }>((token) => new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    xhr.open('POST', '/api/v1' + libraryPath(project))
    xhr.timeout = 45_000
    xhr.responseType = 'json'
    xhr.setRequestHeader('X-ResearchOS-Request', '1')
    xhr.setRequestHeader('Content-Type', 'application/pdf')
    xhr.setRequestHeader('X-Document-Name', encodeURIComponent(file.name))
    if (token) xhr.setRequestHeader('Authorization', 'Bearer ' + token)
    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable) progress(Math.round(event.loaded * 100 / event.total))
    }
    xhr.onload = () => {
      if ((xhr.status === 200 || xhr.status === 201) && xhr.response?.id) {
        resolve({ document: xhr.response, duplicate: xhr.status === 200 })
        return
      }
      const detail = xhr.response?.detail
      reject(new ApiError(xhr.status, typeof detail === 'string' ? detail
        : xhr.status === 413 ? 'This PDF exceeds the upload size limit.' : 'Couldn’t upload the PDF. Try again.'))
    }
    xhr.onerror = () => reject(new ApiError(0, 'Connection lost while uploading. Try again.'))
    xhr.ontimeout = () => reject(new ApiError(408, 'The upload timed out. Try again.'))
    progress(0)
    xhr.send(file)
  }))
}
