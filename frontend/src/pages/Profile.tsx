import { useId } from 'react'
import { Laptop, LogOut, Moon, Sun } from 'lucide-react'
import { useSession } from '../lib/session'
import { setTheme, useThemePreference } from '../lib/theme'
import { formatDate } from '../components/UI'
import { Button } from '../components/ui/button'
import { PageTitle } from '../components/WorkspaceUI'
import { useLogout } from '../lib/useLogout'

const themes = [
  { id: 'light', name: 'Light', Icon: Sun },
  { id: 'dark', name: 'Dark', Icon: Moon },
  { id: 'system', name: 'System', Icon: Laptop },
] as const

export default function Profile() {
  const user = useSession().user!
  const preference = useThemePreference()
  const themeGroup = useId()
  const { logout, busy } = useLogout()

  return (
    <>
      <PageTitle
        title="Account settings"
        description="View your account details and choose how ResearchOS appears."
      />
      <div className="settings-stack">
        <section className="panel profile">
          <h2>Profile</h2>
          <dl>
            <div>
              <dt>Full name</dt>
              <dd>{user.full_name}</dd>
            </div>
            <div>
              <dt>Email address</dt>
              <dd>{user.email}</dd>
            </div>
            <div>
              <dt>Member since</dt>
              <dd>
                <time dateTime={user.created_at}>{formatDate(user.created_at)}</time>
              </dd>
            </div>
          </dl>
        </section>
        <section className="panel profile">
          <h2>Appearance</h2>
          <p>Choose a theme for this browser. System follows your device settings.</p>
          <fieldset className="theme-options">
            <legend className="sr-only">Color theme</legend>
            {themes.map(({ id, name, Icon }) => (
              <label key={id}>
                <input
                  type="radio"
                  name={themeGroup}
                  checked={preference === id}
                  onChange={() => setTheme(id)}
                />
                <span>
                  <Icon size={18} aria-hidden="true" />
                  {name}
                </span>
              </label>
            ))}
          </fieldset>
        </section>
        <section className="panel profile session-panel">
          <div>
            <h2>Session</h2>
            <p>Sign out of ResearchOS in this browser.</p>
          </div>
          <Button variant="outline" disabled={busy} onClick={() => void logout()}>
            <LogOut size={17} aria-hidden="true" /> {busy ? 'Logging out…' : 'Log out'}
          </Button>
        </section>
      </div>
    </>
  )
}
