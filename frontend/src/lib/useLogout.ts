import { useRef, useState } from 'react'
import { toast } from 'sonner'
import { signOut } from './session'

export function useLogout() {
  const locked = useRef(false)
  const [busy, setBusy] = useState(false)
  const logout = async () => {
    if (locked.current) return
    locked.current = true
    setBusy(true)
    try {
      await signOut()
      toast.success('You’re logged out.')
    } catch (error) {
      toast.error((error as Error).message)
    } finally {
      locked.current = false
      setBusy(false)
    }
  }
  return { logout, busy }
}
