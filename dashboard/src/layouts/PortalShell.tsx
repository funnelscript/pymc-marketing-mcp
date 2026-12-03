import React, { useState, useEffect } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { LogOut, Menu, X, type LucideIcon } from "lucide-react";

export interface PortalNavItem {
  to: string;
  label: string;
  icon: LucideIcon;
  end?: boolean;
}

interface PortalShellProps {
  title: string;
  subtitle: string;
  navItems: PortalNavItem[];
  onLogout: () => void;
  footerMeta?: string;
}

export const PortalShell: React.FC<PortalShellProps> = ({
  title,
  subtitle,
  navItems,
  onLogout,
  footerMeta,
}) => {
  const location = useLocation();
  const [mobileOpen, setMobileOpen] = useState(false);

  useEffect(() => {
    setMobileOpen(false);
    document.title = `${title} · PyMC Marketing MCP`;
  }, [location.pathname, title]);

  return (
    <div className="aetheric-shell flex">
      {/* Mobile Header */}
      <header
        className="md:hidden fixed top-0 inset-x-0 h-16 z-40 flex items-center justify-between px-5 border-b border-slate-200/80"
        style={{ background: "rgba(248, 249, 255, 0.88)", backdropFilter: "blur(12px)" }}
      >
        <div className="flex items-center gap-2.5">
          <div
            className="w-8 h-8 rounded-xl flex items-center justify-center text-white font-bold text-sm"
            style={{ background: "var(--primary)" }}
          >
            P
          </div>
          <div>
            <div className="text-sm font-bold leading-tight" style={{ color: "var(--on-surface)" }}>
              PyMC MCP
            </div>
            <div className="text-[11px]" style={{ color: "var(--outline)" }}>
              {subtitle}
            </div>
          </div>
        </div>
        <button
          type="button"
          aria-label="Open menu"
          onClick={() => setMobileOpen(true)}
          className="p-2 rounded-lg"
          style={{ color: "var(--on-surface)" }}
        >
          <Menu size={22} />
        </button>
      </header>

      {/* Mobile Backdrop */}
      {mobileOpen && (
        <div
          className="md:hidden fixed inset-0 z-40 bg-slate-900/35 backdrop-blur-xs"
          onClick={() => setMobileOpen(false)}
        />
      )}

      {/* Fluid Island Double-Bezel Sidebar */}
      <aside
        className={`${
          mobileOpen ? "fixed inset-y-0 start-0 flex" : "hidden md:flex"
        } md:sticky md:top-0 h-dvh w-[300px] shrink-0 p-5 z-50`}
      >
        <div className="sidebar-bezel-outer">
          <div className="sidebar-bezel-inner">
            {mobileOpen && (
              <button
                type="button"
                aria-label="Close menu"
                onClick={() => setMobileOpen(false)}
                className="md:hidden absolute top-5 end-5 p-1.5 rounded-lg"
                style={{ color: "var(--on-surface-variant)" }}
              >
                <X size={20} />
              </button>
            )}

            <div className="flex items-center gap-3 mb-7">
              <div
                className="w-10 h-10 rounded-2xl flex items-center justify-center text-white font-bold text-base shadow-sm"
                style={{ background: "linear-gradient(135deg, var(--primary), var(--primary-container))" }}
              >
                P
              </div>
              <div>
                <div className="text-base font-bold tracking-tight" style={{ color: "var(--on-surface)" }}>
                  PyMC Marketing
                </div>
                <div className="text-xs font-medium" style={{ color: "var(--primary)" }}>
                  {subtitle}
                </div>
              </div>
            </div>

            <nav className="flex-1 space-y-1.5 overflow-y-auto sidebar-nav pr-1">
              {navItems.map((item) => {
                const Icon = item.icon;
                return (
                  <NavLink
                    key={item.to}
                    to={item.to}
                    end={item.end}
                    className={({ isActive }) => `aetheric-nav-link ${isActive ? "active" : ""}`}
                  >
                    <Icon size={18} />
                    <span>{item.label}</span>
                  </NavLink>
                );
              })}
            </nav>

            <div className="pt-4 mt-4 border-t border-slate-200/80 space-y-3">
              {footerMeta && (
                <div className="px-2 text-[11px] font-mono truncate" style={{ color: "var(--outline)" }}>
                  {footerMeta}
                </div>
              )}
              <button
                type="button"
                onClick={onLogout}
                className="w-full aetheric-btn-secondary justify-start"
              >
                <LogOut size={16} />
                <span>Sign Out</span>
              </button>
            </div>
          </div>
        </div>
      </aside>

      {/* Main Content */}
      <main className="flex-1 min-w-0 px-4 sm:px-8 py-6 md:py-8 pt-20 md:pt-8 max-w-6xl mx-auto">
        <Outlet />
      </main>
    </div>
  );
};
