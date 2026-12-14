import { NavLink } from 'react-router-dom'
import { useDashboardNav } from '../hooks'

/**
 * Bottom tab bar for phones (below md), where the sidebar is hidden. Its height
 * is --mobile-nav-h (index.css), which the layout reserves as bottom padding.
 */
export function MobileNav() {
  const { navItems } = useDashboardNav()

  return (
    <nav
      aria-label="Main"
      className="md:hidden fixed inset-x-0 bottom-0 z-40 h-[var(--mobile-nav-h)] pb-[env(safe-area-inset-bottom)] bg-gray-900/95 backdrop-blur border-t border-gray-800"
    >
      <ul className="flex h-full">
        {navItems.map((item) => (
          <li key={item.path} className="flex-1">
            <NavLink
              to={item.path}
              className={({ isActive }) =>
                `flex flex-col items-center justify-center gap-1 h-full text-xs font-medium transition-colors ${
                  isActive ? 'text-flame-400' : 'text-gray-400 hover:text-white'
                }`
              }
            >
              <item.icon className="w-5 h-5" aria-hidden="true" />
              <span>{item.label}</span>
            </NavLink>
          </li>
        ))}
      </ul>
    </nav>
  )
}
