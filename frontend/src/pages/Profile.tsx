import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { LogOut, UserRound } from 'lucide-react'
import { api, signOut, useSession } from '../lib/session'
import type { User } from '../lib/api'
import { formatDate } from '../components/UI'

export default function Profile() {
  const session = useSession()
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const query = useQuery({
    queryKey: ['profile', session.user!.id],
    queryFn: () => api<User>('/auth/me'),
    initialData: session.user!,
    initialDataUpdatedAt: 0,
  })
  const user = query.data
  return (
    <>
      <div className="page-title">
        <div>
          <p className="kicker">
            <span className="kicker-rule" />
            Personal workspace
          </p>
          <h1>Profile</h1>
          <p>Your ResearchOS account details.</p>
        </div>
      </div>
      <section className="panel profile">
        <div className="panel-head">
          <h2>Account details</h2>
          <UserRound size={20} />
        </div>
        {query.isError && (
          <p role="alert" className="error">
            {query.error.message}
          </p>
        )}
        <dl>
          {[
            ['Full name', user.full_name],
            ['Email address', user.email],
            ['Account status', user.is_active ? 'Active' : 'Inactive'],
            ['Email verification', user.is_verified ? 'Verified' : 'Unverified'],
            ['Member since', formatDate(user.created_at)],
          ].map(([label, value]) => (
            <div key={label}>
              <dt>{label}</dt>
              <dd>{value}</dd>
            </div>
          ))}
        </dl>
        <button
          className="btn secondary"
          disabled={busy}
          onClick={async () => {
            setBusy(true)
            try {
              await signOut()
            } catch (err) {
              setError((err as Error).message)
              setBusy(false)
            }
          }}
        >
          <LogOut size={16} />
          Log out
        </button>
        {error && (
          <p role="alert" className="error">
            {error}
          </p>
        )}
      </section>
    </>
  )
}
