import React, { useEffect, useState } from "react";
import { apiFetch } from "../config";
import { useToast } from "../context/ToastContext";
import Footer from "./Footer";
import Sidebar from "./Sidebar";

const AdminUsers = () => {
  const { addToast } = useToast();
  const [users, setUsers] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [form, setForm] = useState({ username: "", password: "", fullname: "", email: "", role: "doctor" });
  const [creating, setCreating] = useState(false);

  const loadUsers = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await apiFetch("/api/admin/users");
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Failed to load users.");
      setUsers(data);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadUsers();
  }, []);

  const handleCreate = async (e) => {
    e.preventDefault();
    setCreating(true);
    setError(null);
    try {
      const res = await apiFetch("/api/admin/users", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(form),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Failed to create user.");
      setUsers((prev) => [...prev, data]);
      setForm({ username: "", password: "", fullname: "", email: "", role: "doctor" });
      addToast(`Created user ${data.username} (${data.role}).`, "success");
    } catch (err) {
      setError(err.message);
      addToast(err.message, "error");
    } finally {
      setCreating(false);
    }
  };

  const handleUpdate = async (userId, patch) => {
    setError(null);
    try {
      const res = await apiFetch(`/api/admin/users/${userId}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(patch),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Failed to update user.");
      setUsers((prev) => prev.map((u) => (u.id === userId ? data : u)));
      addToast(`Updated ${data.username}.`, "success");
    } catch (err) {
      setError(err.message);
      addToast(err.message, "error");
    }
  };

  return (
    <div className="dashboard-container">
      <div className="main-section">
        <Sidebar />
        <div className="dashboard-content">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "24px", borderBottom: "1px solid rgba(16, 92, 112, 0.1)", paddingBottom: "16px" }}>
            <h1 style={{ margin: 0, borderBottom: "none", paddingBottom: 0 }}>User Management (Admin)</h1>
            <img src="/images/nalco.jpg" alt="NALCO Logo" style={{ height: "40px", objectFit: "contain" }} />
          </div>

          {error && (
            <div style={{ padding: "12px 16px", background: "#fee2e2", color: "#991b1b", borderRadius: "8px", marginBottom: "16px" }}>
              {error}
            </div>
          )}

          <div style={{ background: "#fff", border: "1px solid #cbd5e1", borderRadius: "12px", padding: "18px", marginBottom: "24px" }}>
            <h3 style={{ marginTop: 0, color: "#105c70" }}>Create Staff Account</h3>
            <form onSubmit={handleCreate} style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))", gap: "10px", alignItems: "end" }}>
              <input
                type="text"
                placeholder="Username (min 3 chars)"
                value={form.username}
                onChange={(e) => setForm({ ...form, username: e.target.value })}
                required
                style={{ padding: "9px 12px", borderRadius: "6px", border: "1px solid #cbd5e1" }}
              />
              <input
                type="password"
                placeholder="Temp password (min 8 chars)"
                value={form.password}
                onChange={(e) => setForm({ ...form, password: e.target.value })}
                minLength={8}
                required
                style={{ padding: "9px 12px", borderRadius: "6px", border: "1px solid #cbd5e1" }}
              />
              <input
                type="text"
                placeholder="Full Name"
                value={form.fullname}
                onChange={(e) => setForm({ ...form, fullname: e.target.value })}
                style={{ padding: "9px 12px", borderRadius: "6px", border: "1px solid #cbd5e1" }}
              />
              <input
                type="email"
                placeholder="Email"
                value={form.email}
                onChange={(e) => setForm({ ...form, email: e.target.value })}
                style={{ padding: "9px 12px", borderRadius: "6px", border: "1px solid #cbd5e1" }}
              />
              <select
                value={form.role}
                onChange={(e) => setForm({ ...form, role: e.target.value })}
                style={{ padding: "9px 12px", borderRadius: "6px", border: "1px solid #cbd5e1" }}
              >
                <option value="doctor">Doctor</option>
                <option value="lab_tech">Lab Tech</option>
                <option value="admin">Admin</option>
              </select>
              <button
                type="submit"
                disabled={creating}
                style={{ background: "#105c70", color: "#fff", border: "none", padding: "10px 14px", borderRadius: "6px", fontWeight: 600, cursor: "pointer" }}
              >
                {creating ? "Creating..." : "Create User"}
              </button>
            </form>
          </div>

          <div style={{ overflowX: "auto" }}>
            <table className="history-table" style={{ marginTop: 0 }}>
              <thead>
                <tr>
                  <th>Username</th>
                  <th>Name</th>
                  <th>Email</th>
                  <th>Scans</th>
                  <th>Role</th>
                  <th>Status</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {loading ? (
                  <tr><td colSpan="7">Loading users...</td></tr>
                ) : users.length === 0 ? (
                  <tr><td colSpan="7">No users found.</td></tr>
                ) : (
                  users.map((u) => (
                    <tr key={u.id}>
                      <td><strong>{u.username}</strong></td>
                      <td>{u.fullname}</td>
                      <td>{u.email}</td>
                      <td>{u.scansHandled}</td>
                      <td>
                        <select
                          value={u.role}
                          onChange={(e) => handleUpdate(u.id, { role: e.target.value })}
                          style={{ padding: "5px 8px", borderRadius: "6px", border: "1px solid #cbd5e1" }}
                        >
                          <option value="doctor">doctor</option>
                          <option value="lab_tech">lab_tech</option>
                          <option value="admin">admin</option>
                        </select>
                      </td>
                      <td>
                        <span
                          style={{
                            padding: "3px 9px",
                            borderRadius: "999px",
                            fontSize: "0.78rem",
                            fontWeight: 600,
                            background: u.isActive ? "#dcfce7" : "#fee2e2",
                            color: u.isActive ? "#166534" : "#991b1b",
                          }}
                        >
                          {u.isActive ? "Active" : "Disabled"}
                        </span>
                      </td>
                      <td>
                        <button
                          type="button"
                          onClick={() => handleUpdate(u.id, { isActive: !u.isActive })}
                          style={{
                            background: u.isActive ? "#dc2626" : "#16a34a",
                            color: "#fff",
                            border: "none",
                            padding: "6px 10px",
                            borderRadius: "6px",
                            cursor: "pointer",
                            fontSize: "0.8rem",
                          }}
                        >
                          {u.isActive ? "Disable" : "Enable"}
                        </button>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      </div>
      <Footer />
    </div>
  );
};

export default AdminUsers;
