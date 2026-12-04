import { Fragment, useRef, useState, type FormEvent } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowUpRight, FileText, LibraryBig, RotateCcw, Trash2, Upload } from 'lucide-react'
import { Dialog } from './UI'
import { Button } from './ui/button'
import { Skeleton } from './ui/skeleton'
import {
  askResearch, deleteDocument, inspectSource, listDocuments, retryDocument, uploadDocument,
  type Citation, type ResearchAnswer, type ResearchDocument,
} from '../lib/research'
import './research-workspace.css'

const labels = { queued: 'Queued', processing: 'Processing', ready: 'Indexed', failed: 'Needs attention' }
const answerLabels: Record<ResearchAnswer['status'], string> = {
  answered: 'Answer',
  partially_answered: 'Partial answer',
  insufficient_evidence: 'Insufficient evidence',
  conflicting_evidence: 'Conflicting evidence',
}
const errorLabels: Record<string, string> = {
  no_extractable_text: 'No text could be extracted. Scanned PDFs aren’t supported yet.',
  invalid_pdf: 'This PDF is damaged or unreadable.',
  encrypted_pdf: 'Remove password protection before uploading again.',
  page_limit: 'This PDF exceeds the 200-page processing limit.',
  chunk_limit: 'This PDF contains too much text. Try a shorter document.',
  text_limit: 'This PDF contains too much text. Try a shorter document.',
  embedding_unavailable: 'Indexing couldn’t reach the embedding service. Try again.',
  invalid_embedding: 'The embedding service returned an invalid index. Try again.',
  index_outdated: 'Indexing settings changed. Reindex this PDF to include it in answers.',
  processing_timeout: 'Indexing didn’t finish in time. Try again.',
}
const busyStatus = (document: ResearchDocument) => document.status === 'queued' || document.status === 'processing'
const errorMessage = (error: unknown) => error instanceof Error ? error.message : 'Something went wrong. Try again.'
const pageLabel = (pages: number) => `${pages} ${pages === 1 ? 'page' : 'pages'}`
const sizeLabel = (bytes: number) => bytes >= 1024 ** 2
  ? `${(bytes / 1024 ** 2).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`

export function ResearchWorkspace({ projectId, owner }: { projectId: string; owner: string }) {
  const cache = useQueryClient()
  const key = ['research-documents', owner, projectId]
  const input = useRef<HTMLInputElement>(null)
  const [progress, setProgress] = useState(0)
  const [uploadNotice, setUploadNotice] = useState('')
  const [question, setQuestion] = useState('')
  const [submitted, setSubmitted] = useState('')
  const [removing, setRemoving] = useState<{ document: ResearchDocument; trigger: HTMLElement } | null>(null)
  const [showing, setShowing] = useState<{ citation: Citation; trigger: HTMLElement } | null>(null)
  const library = useQuery({
    queryKey: key, queryFn: () => listDocuments(projectId),
    refetchInterval: (query) => query.state.data?.some(busyStatus) ? 1800 : false,
  })
  const items = library.data ?? []
  const indexed = items.filter((item) => item.status === 'ready' && item.error_code !== 'index_outdated').length
  const refresh = () => cache.invalidateQueries({ queryKey: key })
  const upload = useMutation({
    mutationFn: (file: File) => uploadDocument(projectId, file, setProgress),
    onSuccess: ({ duplicate }) => {
      setUploadNotice(duplicate ? 'This PDF is already in the library.' : 'PDF uploaded.')
      return refresh()
    },
  })
  const retry = useMutation({
    mutationFn: (id: string) => retryDocument(projectId, id),
    onSuccess: refresh,
  })
  const answer = useMutation({ mutationFn: (text: string) => askResearch(projectId, text) })
  const remove = useMutation({
    mutationFn: (id: string) => deleteDocument(projectId, id),
    onSuccess: async (_, id) => {
      if (answer.data?.citations.some(item => item.document_id === id)) answer.reset()
      cache.removeQueries({ queryKey: ['research-source', owner, projectId, id] })
      setRemoving(null)
      await refresh()
    },
  })
  const citation = showing?.citation
  const source = useQuery({
    queryKey: ['research-source', owner, projectId, citation?.document_id, citation?.chunk_id],
    queryFn: () => inspectSource(projectId, citation!),
    enabled: Boolean(citation),
    staleTime: 0,
  })

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const text = question.trim()
    if (text.length < 3 || !indexed || answer.isPending || removing) return
    setSubmitted(text)
    answer.mutate(text)
  }

  return (
    <section className="research-workspace" aria-labelledby="research-heading">
      <div className="research-heading">
        <LibraryBig size={19} aria-hidden="true" />
        <div><h2 id="research-heading">Research workspace</h2><p>Index your sources and ask questions grounded in their evidence.</p></div>
      </div>
      <div className="research-columns">
        <section className="research-panel" aria-labelledby="document-heading">
          <header className="research-panel-header">
            <div><h3 id="document-heading">Documents</h3>
              {items.length > 0 && <p>{indexed} of {items.length} indexed</p>}
            </div>
            <Button size="sm" disabled={upload.isPending} onClick={() => input.current?.click()}>
              <Upload size={15} aria-hidden="true" /> Upload PDF
            </Button>
            <input ref={input} type="file" accept=".pdf,application/pdf" className="sr-only" tabIndex={-1}
              aria-label="Choose a PDF"
              onChange={(event) => {
                const file = event.target.files?.[0]
                event.target.value = ''
                if (file) { setUploadNotice(''); upload.mutate(file) }
              }} />
          </header>
          {upload.isPending && <div className="research-upload-progress">
            <span>{progress < 100 ? `Uploading PDF · ${progress}%` : 'Saving PDF…'}</span>
            <progress max={100} value={progress} aria-label="PDF upload progress" />
          </div>}
          {uploadNotice && <p className="research-feedback" role="status">{uploadNotice}</p>}
          {upload.error && <p className="error research-feedback" role="alert">{errorMessage(upload.error)}</p>}
          {retry.error && <p className="error research-feedback" role="alert">{errorMessage(retry.error)}</p>}
          {library.isPending ? <div className="research-placeholder" role="status" aria-label="Loading documents">
            <Skeleton className="research-skeleton" /><Skeleton className="research-skeleton" />
          </div> : library.isError ? <div className="research-placeholder">
            <p role="alert">Couldn’t load the documents.</p>
            <Button variant="outline" size="sm" onClick={() => void library.refetch()}>Try again</Button>
          </div> : !items.length ? <div className="research-placeholder">
            <FileText size={22} aria-hidden="true" /><p className="research-empty-title">No documents yet</p>
            <p>Upload a text-based PDF. Gemini processes its extracted text for search and answers.</p>
          </div> : <ul className="research-documents">
            {items.map((item) => <li key={item.id}>
              <FileText className="research-file-icon" size={17} aria-hidden="true" />
              <div className="research-document-copy">
                <strong>{item.title}</strong>
                <p>{[item.author, item.page_count ? pageLabel(item.page_count) : null, sizeLabel(item.size_bytes)].filter(Boolean).join(' · ')}</p>
                <span className="research-status" data-status={item.error_code === 'index_outdated' ? 'failed' : item.status}>
                  {item.error_code === 'index_outdated' ? 'Reindex needed' : labels[item.status]}
                </span>
                {item.error_code && <p className="research-document-error">{errorLabels[item.error_code] ?? 'Processing failed. Try again.'}</p>}
              </div>
              <div className="research-document-actions">
                {item.can_retry && <Button variant="ghost" size="sm" disabled={retry.isPending}
                  title="Retry indexing" aria-label={`Retry indexing ${item.title}`}
                  onClick={() => retry.mutate(item.id)}><RotateCcw size={16} aria-hidden="true" /></Button>}
                <Button variant="ghost" size="sm" title="Delete document" aria-label={`Delete ${item.title}`}
                  onClick={(event) => { remove.reset(); setRemoving({ document: item, trigger: event.currentTarget }) }}>
                  <Trash2 size={16} aria-hidden="true" />
                </Button>
              </div>
            </li>)}
          </ul>}
        </section>
        <section className="research-panel research-question-panel" aria-labelledby="question-heading">
          <header className="research-panel-header"><div><h3 id="question-heading">Ask your sources</h3>
            <p>Answers cite passages from the documents in this project.</p></div></header>
          <form onSubmit={submit} className="research-question-form">
            <label htmlFor="research-question">Research question</label>
            <textarea id="research-question" rows={3} maxLength={1200} value={question}
              onChange={(event) => setQuestion(event.target.value)}
              placeholder="What do the sources say about…?"
              disabled={!indexed || answer.isPending} />
            <div className="research-question-controls">
              <span>{!indexed && !library.isPending ? 'Index a PDF to ask a question.' : ''}</span>
              <Button type="submit" size="sm" disabled={!indexed || question.trim().length < 3 || answer.isPending || Boolean(removing)}>
                {answer.isPending ? 'Finding evidence…' : 'Ask question'} <ArrowUpRight size={15} aria-hidden="true" />
              </Button>
            </div>
          </form>
          {answer.isPending && <div className="research-reader" role="status"><p>Reading the indexed passages…</p><Skeleton className="research-skeleton" /></div>}
          {answer.error && <p className="error research-feedback" role="alert">{errorMessage(answer.error)}</p>}
          {answer.data && <div className="research-reader" aria-live="polite">
            <h4>{answerLabels[answer.data.status]}</h4>
            <p className="research-asked">{submitted}</p>
            <p className="research-answer-text">{answer.data.answer.split(/(\[\d+\])/).map((part, index) => {
              const match = part.match(/^\[(\d+)\]$/)
              const item = match && answer.data?.citations.find(entry => entry.reference === Number(match[1]))
              return item ? <button key={index} type="button" className="research-citation"
                aria-label={`Source ${item.reference}, ${item.title}, page ${item.page}`}
                onClick={(event) => setShowing({ citation: item, trigger: event.currentTarget })}>{item.reference}</button>
                : <Fragment key={index}>{part}</Fragment>
            })}</p>
            {answer.data.missing && <div className="research-missing">
              <strong>What the sources don’t establish</strong>
              <p>{answer.data.missing}</p>
            </div>}
            {answer.data.citations.length > 0 && <ol className="research-sources" aria-label="Cited sources">
              {answer.data.citations.map((item) => <li key={item.reference}>
                <button type="button" onClick={(event) => setShowing({ citation: item, trigger: event.currentTarget })}>
                  <span className="research-citation-label">{item.reference}</span>
                  <span>{item.title}<small>Page {item.page}</small></span>
                  <ArrowUpRight size={14} aria-hidden="true" />
                </button>
              </li>)}
            </ol>}
          </div>}
        </section>
      </div>
      {removing && <Dialog title="Delete document" description="The PDF and its indexed passages will be removed from this project."
        close={() => setRemoving(null)} returnFocus={removing.trigger} busy={remove.isPending}>
        <p className="research-delete-name">{removing.document.title}</p>
        {remove.error && <p className="error form-error" role="alert">{errorMessage(remove.error)}</p>}
        <div className="actions form-actions">
          <Button variant="outline" data-initial-focus disabled={remove.isPending} onClick={() => setRemoving(null)}>Cancel</Button>
          <Button variant="destructive" disabled={remove.isPending || answer.isPending} onClick={() => remove.mutate(removing.document.id)}>
            {remove.isPending ? 'Deleting…' : 'Delete document'}
          </Button>
        </div>
      </Dialog>}
      {showing && <Dialog title="Source passage" description={`${showing.citation.title} · Page ${showing.citation.page}`}
        close={() => setShowing(null)} returnFocus={showing.trigger}>
        {source.isPending ? <p role="status">Opening passage…</p>
          : source.isError ? <p className="error" role="alert">{errorMessage(source.error)}</p>
          : <blockquote className="research-excerpt">{source.data?.excerpt}</blockquote>}
        <div className="actions form-actions"><Button variant="outline" onClick={() => setShowing(null)}>Close</Button></div>
      </Dialog>}
    </section>
  )
}
