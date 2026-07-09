import { AuthProvider, useAuth } from "./auth/AuthContext";
import LoginPage from "./auth/LoginPage";

function Shell() {
  const { user, loading, logout } = useAuth();
  if (loading) return null;
  if (!user) return <LoginPage />;
  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <header className="flex items-center justify-between border-b bg-white px-4 py-2">
        <h1 className="text-lg font-bold">אחזקה חזויה — סניפי בנק הפועלים</h1>
        <div className="flex items-center gap-3 text-sm">
          <span>{user.display_name}</span>
          <button onClick={logout} className="text-blue-700">התנתקות</button>
        </div>
      </header>
      <main className="p-4">בקרוב: תמונת מצב ארצית</main>
    </div>
  );
}

export default function App() {
  return (
    <AuthProvider>
      <Shell />
    </AuthProvider>
  );
}
