import React from "react";

import { PlaceholderNotice } from "../components/PlaceholderNotice";
import { StatusBadge } from "../components/StatusBadge";

export const AdminWorkspacePage: React.FC = () => {
  return (
    <>
      <PlaceholderNotice
        title="Administrator Console — Development Placeholder"
        description="Layout shell only. Account provisioning, RBAC enforcement, tamper-evident audit verification, and configuration management are not yet implemented. Admins remain excluded from case evidence by architecture."
      />

      <div className="grid-two">
        <section className="panel">
          <h3 className="panel-title">User &amp; Role Administration</h3>
          <p className="panel-subtitle">Local account management not yet implemented.</p>
          <StatusBadge tone="neutral" label="NOT IMPLEMENTED" />
        </section>

        <section className="panel">
          <h3 className="panel-title">Tamper-Evident Audit Log Viewer</h3>
          <p className="panel-subtitle">
            Append-only hash-chained audit service not yet implemented.
          </p>
          <StatusBadge tone="neutral" label="NOT IMPLEMENTED" />
        </section>

        <section className="panel">
          <h3 className="panel-title">Application Configuration</h3>
          <p className="panel-subtitle">
            Admin policy configuration controls not yet implemented.
          </p>
          <StatusBadge tone="neutral" label="NOT IMPLEMENTED" />
        </section>

        <section className="panel">
          <h3 className="panel-title">Case Access Policy</h3>
          <p className="panel-subtitle">
            Administrators are prohibited from accessing case contents or evidence.
          </p>
          <StatusBadge tone="warn" label="STRICTLY DENIED BY DESIGN" />
        </section>
      </div>
    </>
  );
};
