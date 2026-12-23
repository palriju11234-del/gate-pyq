import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { ProtectedRoute } from "./components/ProtectedRoute";
import { AuthProvider } from "./lib/auth-context";
import { GeneratingPage } from "./pages/GeneratingPage";
import { LoginPage } from "./pages/LoginPage";
import { PracticeSessionPage } from "./pages/PracticeSessionPage";
import { PreviewPage } from "./pages/PreviewPage";
import { ProgressPage } from "./pages/ProgressPage";
import { ResultsPage } from "./pages/ResultsPage";
import { SetupPage } from "./pages/SetupPage";
import { TestSessionPage } from "./pages/TestSessionPage";

export function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route path="/register" element={<LoginPage />} />
          <Route path="/reset-password" element={<LoginPage />} />

          <Route element={<ProtectedRoute />}>
            <Route element={<Layout />}>
              <Route path="/" element={<SetupPage />} />
              <Route path="/setup" element={<SetupPage />} />
              <Route path="/preview" element={<PreviewPage />} />
              <Route path="/generating" element={<GeneratingPage />} />
              <Route
                path="/session/practice/:id"
                element={<PracticeSessionPage />}
              />
              <Route path="/session/test/:id" element={<TestSessionPage />} />
              <Route path="/results/:id" element={<ResultsPage />} />
              <Route path="/progress" element={<ProgressPage />} />
              <Route path="/history" element={<ProgressPage />} />
            </Route>
          </Route>

          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  );
}

export default App;
