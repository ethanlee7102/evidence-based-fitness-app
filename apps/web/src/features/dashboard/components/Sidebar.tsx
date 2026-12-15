import { NavLink } from 'react-router-dom'
import { LogOut, Save } from 'lucide-react'
import { useDashboardNav } from '../hooks'

interface SidebarProps {
  className?: string
}

export function Sidebar({ className = '' }: SidebarProps) {
  const { navItems, canSaveProgress, openSaveProgress, signOutAndLeave, signOutLabel } = useDashboardNav()

  return (
    <aside className={`flex flex-col bg-sunken border-r border-line ${className}`}>
      <div className="p-6">
        <h1 className="text-lg font-medium text-fg">Load Theory</h1>
      </div>

      <nav className="flex-1 px-4">
        <ul className="space-y-1">
          {navItems.map((item) => (
            <li key={item.path}>
              <NavLink
                to={item.path}
                className={({ isActive }) =>
                  `flex items-center gap-3 px-4 py-3 rounded-lg transition-colors ${
                    isActive
                      ? 'bg-accent/20 text-accent-text'
                      : 'text-fg-2 hover:bg-raised hover:text-fg'
                  }`
                }
              >
                <item.icon className="w-5 h-5" />
                <span>{item.label}</span>
              </NavLink>
            </li>
          ))}
        </ul>
      </nav>

      <div className="p-4 border-t border-line space-y-1">
        {canSaveProgress && (
          <button
            type="button"
            onClick={openSaveProgress}
            className="flex items-center gap-3 w-full px-4 py-3 rounded-lg text-accent-text hover:bg-raised hover:text-accent-text-hover transition-colors"
          >
            <Save className="w-5 h-5" />
            <span>Save progress</span>
          </button>
        )}
        <button
          type="button"
          onClick={signOutAndLeave}
          className="flex items-center gap-3 w-full px-4 py-3 rounded-lg text-fg-2 hover:bg-raised hover:text-fg transition-colors"
        >
          <LogOut className="w-5 h-5" />
          <span>{signOutLabel}</span>
        </button>
      </div>
    </aside>
  )
}
