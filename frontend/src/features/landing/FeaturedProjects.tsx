import { useEffect, useState } from 'react'
import { ArrowUpRight, ChevronRight } from 'lucide-react'
import { ConstellationProjection } from '../visualization/ConstellationProjection'
import { featuredSamples, sampleInvestigation, type FeaturedSampleId } from '../workspace-preview/samples'

export function FeaturedProjects({
  onPreview,
  onOpen,
}: {
  onPreview: (id: FeaturedSampleId) => void
  onOpen: (id: FeaturedSampleId) => void
}) {
  const [activeId, setActive] = useState<FeaturedSampleId>(sampleInvestigation.id)
  const active = featuredSamples.find(({ id }) => id === activeId) ?? sampleInvestigation

  useEffect(() => onPreview(activeId), [activeId, onPreview])

  return (
    <section id="examples" className="featured-projects research-bound" aria-labelledby="featured-title" tabIndex={-1}>
      <div className="chapter-heading featured-heading">
        <p className="research-kicker">Featured projects · Sample data</p>
        <h2 id="featured-title">Follow three different questions.</h2>
        <p>Explore three investigations, then open one in the sample workspace.</p>
      </div>

      <div className="featured-desktop">
        <ul className="featured-picker" aria-label="Sample investigations">
          {featuredSamples.map(({ id, name, category }) => (
            <li key={id}>
              <button type="button" aria-pressed={id === active.id} aria-controls="featured-preview"
                onPointerMove={(event) => {
                  if (id !== activeId && event.pointerType !== 'touch') setActive(id)
                }}
                onFocus={() => setActive(id)} onClick={() => setActive(id)}>
                <span><strong>{name}</strong><small>{category}</small></span>
                <ChevronRight size={18} aria-hidden="true" />
              </button>
            </li>
          ))}
        </ul>
        <article id="featured-preview" className="featured-preview" aria-label="Selected project preview">
          <div aria-live="polite" aria-atomic="true">
            <p className="featured-category">{active.category}</p>
            <h3>{active.question}</h3>
            <p>{active.description}</p>
          </div>
          <a className="chapter-link" href="#product" onClick={() => onOpen(active.id)}>
            Open in sample workspace <ArrowUpRight size={16} aria-hidden="true" />
          </a>
        </article>
      </div>

      <ul className="featured-cards" aria-label="Sample investigations">
        {featuredSamples.map(({ id, name, category, question, description }) => (
          <li key={id}>
            <article aria-labelledby={'sample-' + id}>
              <div className="featured-card-poster specimen-field" aria-hidden="true">
                <ConstellationProjection stage={1} study={id} />
              </div>
              <div className="featured-card-copy">
                <p className="featured-category">{category}</p>
                <h3 id={'sample-' + id}>{name}</h3>
                <p className="featured-card-question">{question}</p>
                <p>{description}</p>
                <a className="chapter-link" href="#product" onClick={() => onOpen(id)}>
                  Open {name} <ArrowUpRight size={16} aria-hidden="true" />
                </a>
              </div>
            </article>
          </li>
        ))}
      </ul>
    </section>
  )
}
