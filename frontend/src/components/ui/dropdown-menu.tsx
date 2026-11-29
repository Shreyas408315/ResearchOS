// shadcn/ui's Base UI menu composition. Positioning and keyboard behavior are handled by Base UI.
import { Menu } from '@base-ui/react/menu'

export const DropdownMenu = Menu.Root
export const DropdownMenuTrigger = Menu.Trigger
export const DropdownMenuItem = Menu.Item

export function DropdownMenuContent({ children, ...props }: Menu.Popup.Props) {
  return (
    <Menu.Portal>
      <Menu.Positioner align="end" sideOffset={6} className="menu-positioner">
        <Menu.Popup data-slot="dropdown-menu-content" className="dropdown-content" {...props}>
          {children}
        </Menu.Popup>
      </Menu.Positioner>
    </Menu.Portal>
  )
}
