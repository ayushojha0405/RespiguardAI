import React from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import LandingPage from "./components/LandingPage";
import LoginPage from "./components/LoginPage";
import Dashboard from "./components/Dashboard";
import Sidebar from "./components/Sidebar";
import ReportScan from "./components/ReportScan";
import History from "./components/History";
import TestLab from "./components/TestLab";
import HelpDocs from "./components/HelpDocs";
import Check from "./components/Check";
import FinalReport from "./components/FinalReport";
import MyProfile from "./components/MyProfile";
import Analytics from "./components/Analytics";
import AdminUsers from "./components/AdminUsers";
import CompareScans from "./components/CompareScans";
import Feedback from "./components/Feedback";
import { ToastProvider } from "./context/ToastContext";
import "./App.css";

const ProtectedRoute = ({ children }) => {
  const token = localStorage.getItem("token");
  if (!token) {
    return <Navigate to="/login" replace />;
  }
  return children;
};

function App() {
  return (
    <ToastProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/" element={<LandingPage />} />
          <Route path="/login" element={<LoginPage />} />
          <Route path="/dashboard" element={<ProtectedRoute><Dashboard /></ProtectedRoute>} />
          <Route path="/sidebar" element={<ProtectedRoute><Sidebar /></ProtectedRoute>} />
          <Route path="/reportscan" element={<ProtectedRoute><ReportScan /></ProtectedRoute>} />
          <Route path="/history" element={<ProtectedRoute><History /></ProtectedRoute>} />
          <Route path="/testlab" element={<ProtectedRoute><TestLab /></ProtectedRoute>} />
          <Route path="/Check" element={<ProtectedRoute><Check /></ProtectedRoute>} />
          <Route path="/helpdocs" element={<ProtectedRoute><HelpDocs /></ProtectedRoute>} />
          <Route path="/final-report" element={<ProtectedRoute><FinalReport /></ProtectedRoute>} />
          <Route path="/compare" element={<ProtectedRoute><CompareScans /></ProtectedRoute>} />
          <Route path="/myprofile" element={<ProtectedRoute><MyProfile /></ProtectedRoute>} />
          <Route path="/admin/users" element={<ProtectedRoute><AdminUsers /></ProtectedRoute>} />
          <Route path="/analytics" element={<ProtectedRoute><Analytics /></ProtectedRoute>} />
          <Route path="/feedback" element={<ProtectedRoute><Feedback /></ProtectedRoute>} />
        </Routes>
      </BrowserRouter>
    </ToastProvider>
  );
}

export default App;
