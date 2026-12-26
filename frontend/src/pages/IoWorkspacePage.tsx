import React from "react";

import { PlaceholderNotice } from "../components/PlaceholderNotice";
import { StatusBadge } from "../components/StatusBadge";

export const IoWorkspacePage: React.FC = () => {
  return (
    <>
      <PlaceholderNotice
        title="Investigating Officer (IO) Dashboard — Development Placeholder"
        description="Layout shell only. Real authentication, case isolation, evidence folder selection, deterministic tools, and task controls will be wired in subsequent phases."
      />

      <div className="grid-two">
        <section className="panel">
          <h3 className="panel-title">Assigned Cases</h3>
          <p className="panel-subtitle">Case management module not yet implemented.</p>
          <StatusBadge tone="neutral" label="NOT IMPLEMENTED" />
        </section>

        <section className="panel">
          <h3 className="panel-title">Evidence Inventory &amp; SHA-256 Integrity</h3>
          <p className="panel-subtitle">
            Read-only folder registration and hashing not yet implemented.
          </p>
          <StatusBadge tone="neutral" label="NOT IMPLEMENTED" />
        </section>

        <section className="panel">
          <h3 className="panel-title">Deterministic Task Queue</h3>
          <p className="panel-subtitle">
            Agent controller and pause/resume/cancel task runners not yet implemented.
          </p>
          <StatusBadge tone="neutral" label="NOT IMPLEMENTED" />
        </section>

        <section className="panel">
          <h3 className="panel-title">Structured Documents</h3>
          <p className="panel-subtitle">
            Isolated report generation module not yet implemented.
          </p>
          <StatusBadge tone="neutral" label="NOT IMPLEMENTED" />
        </section>
      </div>
    </>
  );
};
