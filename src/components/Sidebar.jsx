import React, { useState } from "react";
import { NavLink, useNavigate } from "react-router-dom";
import { clearSession } from "../config";
import "./../styles/Sidebar.css";

const Sidebar = () => {
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);

  const handleLogout = (e) => {
    e.preventDefault();
    setOpen(false);
    clearSession();
    navigate("/login");
  };

  const closeDrawer = () => setOpen(false);
  const isAdmin = localStorage.getItem("userRole") === "admin";

  return (
    <>
      <button
        type="button"
        className="mobile-menu-toggle"
        onClick={() => setOpen((v) => !v)}
        aria-label="Toggle navigation menu"
        aria-expanded={open}
      >
        {open ? "✕" : "☰"}
      </button>

      {open && <div className="sidebar-backdrop" onClick={closeDrawer} aria-hidden="true" />}

      <aside className={`sidebar ${open ? "open" : ""}`}>
        <div className="logo">RespiGuard AI</div>
        <nav className="nav-links">
          <NavLink to="/dashboard" onClick={closeDrawer}>Dashboard</NavLink>
          <NavLink to="/reportscan" onClick={closeDrawer}>Report Scan</NavLink>
          <NavLink to="/Check" onClick={closeDrawer}>Pending Queue</NavLink>
          <NavLink to="/history" onClick={closeDrawer}>History</NavLink>
          <NavLink to="/compare" onClick={closeDrawer}>Compare</NavLink>
          <NavLink to="/analytics" onClick={closeDrawer}>Analytics</NavLink>
          <NavLink to="/testlab" onClick={closeDrawer}>Test Lab</NavLink>
          <NavLink to="/helpdocs" onClick={closeDrawer}>Help & Docs</NavLink>
          <NavLink to="/feedback" onClick={closeDrawer}>Feedback</NavLink>
          {isAdmin && <NavLink to="/admin/users" onClick={closeDrawer}>Users (Admin)</NavLink>}
        </nav>
        <div className="bottom-links">
          <NavLink to="/myprofile" onClick={closeDrawer}>My Profile</NavLink>
          <a href="/login" onClick={handleLogout}>Logout</a>
        </div>
      </aside>
    </>
  );
};

export default Sidebar;
