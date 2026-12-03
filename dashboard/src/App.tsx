import React from "react";
import { Navigate, Route, Routes, useNavigate } from "react-router-dom";
import {
  Activity,
  Flame,
  HelpCircle,
  LayoutDashboard,
  Lock,
  Server,
  Users,
} from "lucide-react";
import "./teaser.css";
import { AuthProvider } from "./contexts/AuthContext";
import { Navbar } from "./components/Navbar";
import { TeaserLandingPage } from "./components/TeaserLandingPage";
import { PortalShell, type PortalNavItem } from "./layouts/PortalShell";
import { PortalLogin } from "./pages/PortalLogin";
import {
  AdminAnalyticsPage,
  AdminMcpConfigPage,
  AdminOverviewPage,
  AdminSystemHealthPage,
  AdminUsersPage,
} from "./pages/AdminPages";
import {
  UserHowToUsePage,
  UserOverviewPage,
  UserSecurityPage,
} from "./pages/MemberPages";
import {
  getAdminToken,
  getMemberToken,
  setAdminToken,
  setMemberToken,
} from "./api/portalClient";

const LandingPage: React.FC = () => {
  const navigate = useNavigate();
  return (
    <div className="teaser-site min-h-screen flex flex-col">
      <Navbar
        activeTab="user"
        setActiveTab={() => {}}
        onOpenAuth={() => navigate("/users/login")}
      />
      <main id="main-content" className="flex-1" tabIndex={-1}>
        <TeaserLandingPage />
      </main>
      <footer className="teaser-footer">
        <div className="teaser-container teaser-footer-row">
          <p>PyMC Marketing MCP · Open-source marketing science</p>
          <nav aria-label="Footer navigation">
            <a
              href="https://github.com/funnelscript/pymc-marketing-mcp"
              target="_blank"
              rel="noopener noreferrer"
              aria-label="GitHub (opens in a new tab)"
            >
              GitHub
            </a>
            <a
              href="https://github.com/funnelscript/pymc-marketing-mcp/blob/main/docs/README.md"
              target="_blank"
              rel="noopener noreferrer"
              aria-label="Documentation (opens in a new tab)"
            >
              Documentation
            </a>
            <a
              href="https://github.com/funnelscript/pymc-marketing-mcp/blob/main/LICENSE"
              target="_blank"
              rel="noopener noreferrer"
              aria-label="Apache 2.0 License (opens in a new tab)"
            >
              Apache 2.0
            </a>
          </nav>
        </div>
      </footer>
    </div>
  );
};

const ProtectedAdmin: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  if (!getAdminToken()) {
    return <Navigate to="/admin/login" replace />;
  }
  return <>{children}</>;
};

const ProtectedMember: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  if (!getMemberToken()) {
    return <Navigate to="/users/login" replace />;
  }
  return <>{children}</>;
};

const ADMIN_NAV: PortalNavItem[] = [
  { to: "/admin", label: "Overview", icon: LayoutDashboard, end: true },
  { to: "/admin/users", label: "Users & Codes", icon: Users },
  { to: "/admin/mcp-config", label: "MCP & OAuth Config", icon: Server },
  { to: "/admin/system-health", label: "System Health", icon: Activity },
  { to: "/admin/skills-analytics", label: "Skills Analytics", icon: Flame },
];

const MEMBER_NAV: PortalNavItem[] = [
  { to: "/users", label: "Overview", icon: LayoutDashboard, end: true },
  { to: "/users/security", label: "API Keys & Security", icon: Lock },
  { to: "/users/how-to-use", label: "How to Use", icon: HelpCircle },
];

const AdminShellWrapper: React.FC = () => {
  const navigate = useNavigate();
  return (
    <PortalShell
      title="Admin Console"
      subtitle="Admin Control Plane"
      navItems={ADMIN_NAV}
      footerMeta="Aetheric Precision · v0.4.0"
      onLogout={() => {
        setAdminToken(null);
        navigate("/admin/login", { replace: true });
      }}
    />
  );
};

const MemberShellWrapper: React.FC = () => {
  const navigate = useNavigate();
  return (
    <PortalShell
      title="Member Portal"
      subtitle="Member Workspace"
      navItems={MEMBER_NAV}
      footerMeta="PyMC Marketing MCP"
      onLogout={() => {
        setMemberToken(null);
        navigate("/users/login", { replace: true });
      }}
    />
  );
};

export function App() {
  return (
    <AuthProvider>
      <Routes>
        <Route path="/" element={<LandingPage />} />

        {/* Admin Portal */}
        <Route path="/admin/login" element={<PortalLogin mode="admin" />} />
        <Route
          path="/admin"
          element={
            <ProtectedAdmin>
              <AdminShellWrapper />
            </ProtectedAdmin>
          }
        >
          <Route index element={<AdminOverviewPage />} />
          <Route path="users" element={<AdminUsersPage />} />
          <Route path="mcp-config" element={<AdminMcpConfigPage />} />
          <Route path="system-health" element={<AdminSystemHealthPage />} />
          <Route path="skills-analytics" element={<AdminAnalyticsPage />} />
        </Route>

        {/* Member Portal */}
        <Route path="/users/login" element={<PortalLogin mode="member" />} />
        <Route
          path="/users"
          element={
            <ProtectedMember>
              <MemberShellWrapper />
            </ProtectedMember>
          }
        >
          <Route index element={<UserOverviewPage />} />
          <Route path="security" element={<UserSecurityPage />} />
          <Route path="how-to-use" element={<UserHowToUsePage />} />
        </Route>

        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </AuthProvider>
  );
}

export default App;
