import { BrowserRouter, Route, Routes } from "react-router-dom";
import { AuthProvider, useAuth } from "./auth/AuthContext";
import LoginPage from "./auth/LoginPage";
import BranchPage from "./branch/BranchPage";
import OverviewPage from "./overview/OverviewPage";
import PlaceholderPage from "./pages/PlaceholderPage";
import Header from "./shell/Header";

function Shell() {
  const { user, loading } = useAuth();
  if (loading) return null;
  if (!user) return <LoginPage />;
  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <Header />
      {/* pt-28 reserves space under the fixed header (title/badge/clock row + tab row) */}
      <main className="px-4 pb-8 pt-28">
        <Routes>
          <Route path="/" element={<OverviewPage />} />
          <Route path="/branch" element={<BranchPage />} />
          <Route path="/alerts" element={<PlaceholderPage label="התראות" />} />
          <Route path="/insights" element={<PlaceholderPage label="תובנות AI" />} />
          <Route path="/energy" element={<PlaceholderPage label="אנרגיה" />} />
        </Routes>
      </main>
    </div>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <Shell />
      </AuthProvider>
    </BrowserRouter>
  );
}
