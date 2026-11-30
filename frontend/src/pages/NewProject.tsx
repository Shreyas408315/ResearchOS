import { Link, useLocation, useNavigate } from 'react-router-dom'
import { ScanSearch } from 'lucide-react'
import { toast } from 'sonner'
import { ProjectForm } from '../components/ProjectForm'
import { useCreateProject } from '../lib/projects'
import { readQuestion } from '../lib/projectQuestion'

export default function NewProject() {
  const navigate = useNavigate()
  const { state } = useLocation()
  const create = useCreateProject()
  const question = readQuestion(state?.question)

  return (
    <section className="panel starting-project" aria-labelledby="create-title">
      <span className="feature-icon">
        <ScanSearch size={21} aria-hidden="true" />
      </span>
      <h1 id="create-title">Start an investigation</h1>
      <p>
        {question
          ? 'Your question is in the description. Name this project so you can find it later.'
          : 'Name your project and add the question or context you want to return to.'}
      </p>
      <ProjectForm
        initial={{ name: '', description: question }}
        submit={async (values) => {
          const project = await create(values)
          toast.success('Project created.')
          navigate('/projects/' + project.id, { replace: true })
        }}
      />
      <Link className="arrow-link" to="/dashboard">
        Back to dashboard
      </Link>
    </section>
  )
}
