import { Navigate, Route, Routes } from "react-router-dom";
import type { ReactNode } from "react";
import { useAuth } from "./auth";
import Layout from "./components/Layout";
import { Spinner } from "./components/ui";
import Admin from "./pages/Admin";
import Conversation from "./pages/Conversation";
import Dashboard from "./pages/Dashboard";
import InvestigationReport from "./pages/InvestigationReport";
import { Approvals, Audit, Knowledge, PrdList, Tasks, Workflow } from "./pages/Lists";
import Login from "./pages/Login";
import NewRequest from "./pages/NewRequest";
import Prd from "./pages/Prd";
import Workspace from "./pages/Workspace";

function Protected({ children }: { children: ReactNode }) {
  const { user, loading } = useAuth();
  if (loading) return <Spinner />;
  return user ? <>{children}</> : <Navigate to="/login" replace />;
}

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route element={<Protected><Layout /></Protected>}>
        <Route index element={<Dashboard />} />
        <Route path="requests/new" element={<NewRequest />} />
        <Route path="requests/:id" element={<Workspace />} />
        <Route path="requests/:id/conversation" element={<Conversation />} />
        <Route path="investigations/:id" element={<InvestigationReport />} />
        <Route path="workflow" element={<Workflow />} />
        <Route path="approvals" element={<Approvals />} />
        <Route path="prds" element={<PrdList />} />
        <Route path="prds/:id" element={<Prd />} />
        <Route path="tasks" element={<Tasks />} />
        <Route path="knowledge" element={<Knowledge />} />
        <Route path="audit" element={<Audit />} />
        <Route path="admin" element={<Admin />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}
