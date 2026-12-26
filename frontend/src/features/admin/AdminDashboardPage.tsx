import React from "react";
import { Link } from "react-router-dom";

import { PlaceholderNotice } from "../../components/PlaceholderNotice";
import { StatusBadge } from "../../components/StatusBadge";
import { useAuth } from "../auth/AuthContext";

export const AdminDashboardPage: React.FC = () => {
  const { user } = useAuth();

  return (
    <>
      <section className="panel">
        <h3 className="panel-title">Administrator Overview</h3>
        <p className="panel-subtitle">
          Signed in as{" "}
          <strong>
            {user?.display_name} ({user?.username})
          </strong>{" "}
          | Role: <StatusBadge tone="ok" label={user?.role ?? "ADMIN"} />
        </p>

        <div className="toolbar-row">
          <Link className="btn-primary" to="/admin/accounts" style={{ textDecoration: "none" }}>
            Manage Accounts
          </Link>
          <Link className="btn" to="/admin/audit" style={{ textDecoration: "none" }}>
            View Audit Log
          </Link>
        </div>
      </section>

      <PlaceholderNotice
        title="Strict Separation of Duties Active"
        description="Administrator privileges allow account provisioning, role governance, password resets, and audit log inspection/export. Access to cases, evidence files, analysis tools, and investigation chat is strictly denied by the backend."
      />
    </>
  );
};
