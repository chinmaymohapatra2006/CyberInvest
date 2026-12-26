import React, { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";

import { ApiClientError, type CyberInvestApiClient } from "../../services/apiClient";
import type {
  CaseDetail,
  CaseLegalReference,
  LegalPackageStatus,
  LegalProvisionDetailResponse,
  LegalSearchResult
} from "../../types/api";

export interface CaseLegalPageProps {
  client: CyberInvestApiClient;
}

const PERSISTENT_DISCLAIMER =
  "Legal information is provided for reference and investigation support only. " +
  "It is not a legal opinion. Verify applicable provisions, amendments and procedural " +
  "requirements with the competent Legal Cell or qualified legal professional.";

export const CaseLegalPage: React.FC<CaseLegalPageProps> = ({ client }) => {
  const { caseId = "" } = useParams<{ caseId: string }>();

  const [caseDetail, setCaseDetail] = useState<CaseDetail | null>(null);
  const [packages, setPackages] = useState<LegalPackageStatus[]>([]);
  const [searchResults, setSearchResults] = useState<LegalSearchResult[]>([]);
  const [selectedDetail, setSelectedDetail] = useState<LegalProvisionDetailResponse | null>(null);
  const [caseRefs, setCaseRefs] = useState<CaseLegalReference[]>([]);

  const [actFilter, setActFilter] = useState("");
  const [sectionLookup, setSectionLookup] = useState("");
  const [queryText, setQueryText] = useState("");

  const [advisoryQuestion, setAdvisoryQuestion] = useState("");
  const [advisoryFacts, setAdvisoryFacts] = useState("");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const loadInitial = useCallback(async () => {
    if (!caseId) return;
    setErrorMsg(null);
    try {
      const [detailRes, pkgRes, hitsRes, refsRes] = await Promise.all([
        client.getCaseDetail(caseId),
        client.listLegalPackageStatus(),
        client.searchLegalProvisions({}),
        client.listCaseLegalReferences(caseId)
      ]);
      setCaseDetail(detailRes);
      setPackages(pkgRes);
      setSearchResults(hitsRes);
      setCaseRefs(refsRes);
    } catch (err) {
      setErrorMsg(
        err instanceof ApiClientError ? err.message : "Failed to load legal reference workspace."
      );
    }
  }, [caseId, client]);

  useEffect(() => {
    void loadInitial();
  }, [loadInitial]);

  const handleSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    try {
      const hits = await client.searchLegalProvisions({
        act_code: actFilter || undefined,
        section_number: sectionLookup.trim() || undefined,
        query: queryText.trim() || undefined,
        incident_date: caseDetail?.incident_date || undefined
      });
      setSearchResults(hits);
    } catch (err) {
      setErrorMsg(err instanceof ApiClientError ? err.message : "Legal search failed.");
    }
  };

  const handleInspectProvision = async (provisionId: string) => {
    setErrorMsg(null);
    try {
      const detail = await client.getLegalProvisionDetail(
        provisionId,
        caseDetail?.incident_date || undefined
      );
      setSelectedDetail(detail);
    } catch (err) {
      setErrorMsg(err instanceof ApiClientError ? err.message : "Failed to load provision detail.");
    }
  };

  const handleRequestAdvisory = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!caseId || !advisoryQuestion.trim()) return;
    setErrorMsg(null);
    try {
      await client.requestCaseLegalAdvisory(caseId, {
        question_asked: advisoryQuestion.trim(),
        selected_facts: advisoryFacts
          .split("\n")
          .map((s) => s.trim())
          .filter(Boolean)
      });
      setAdvisoryQuestion("");
      setCaseRefs(await client.listCaseLegalReferences(caseId));
    } catch (err) {
      setErrorMsg(err instanceof ApiClientError ? err.message : "Legal advisory lookup failed.");
    }
  };

  const handleMarkReview = async (refId: string) => {
    setErrorMsg(null);
    try {
      await client.markCaseLegalReview(caseId, refId, "Flagged by IO for Legal Cell consultation.");
      setCaseRefs(await client.listCaseLegalReferences(caseId));
    } catch (err) {
      setErrorMsg(err instanceof ApiClientError ? err.message : "Failed to mark for review.");
    }
  };

  return (
    <section className="stack">
      <div className="card">
        <div className="toolbar-row" style={{ justifyContent: "space-between", alignItems: "center" }}>
          <div>
            <h2 style={{ margin: 0 }}>
              Indian Legal Reference & Advisory — {caseDetail?.crime_number ?? caseId}
            </h2>
            {caseDetail && (
              <small className="muted">
                Incident Date Reference: {caseDetail.incident_date}
              </small>
            )}
          </div>
          <div className="toolbar-row">
            <Link className="btn" to={`/io/cases/${caseId}`} style={{ textDecoration: "none" }}>
              Case Overview
            </Link>
            <Link
              className="btn"
              to={`/io/cases/${caseId}/guidance`}
              style={{ textDecoration: "none" }}
            >
              Guidance
            </Link>
          </div>
        </div>

        <div
          role="note"
          style={{
            marginTop: "10px",
            padding: "10px",
            background: "#fff8e1",
            border: "1px solid #d9822b",
            borderRadius: "6px",
            fontSize: "0.88rem"
          }}
        >
          <strong>Mandatory Disclaimer:</strong> {PERSISTENT_DISCLAIMER}
        </div>

        {packages.map((p) => (
          <div key={p.id} className="muted" style={{ marginTop: "6px", fontSize: "0.82rem" }}>
            Offline Package: <strong>{p.package_version}</strong> • Status:{" "}
            <strong>{p.status}</strong> ({p.provisions_count} provisions, verified{" "}
            {p.source_verified_at.slice(0, 10)})
          </div>
        ))}

        {errorMsg && (
          <div className="error-banner" role="alert" style={{ marginTop: "10px" }}>
            {errorMsg}
          </div>
        )}
      </div>

      <form className="card" onSubmit={(e) => void handleSearch(e)}>
        <h3 style={{ marginTop: 0 }}>Search Offline Verified Legal Sources</h3>
        <div className="toolbar-row" style={{ flexWrap: "wrap", gap: "8px" }}>
          <select
            aria-label="Filter by Act"
            value={actFilter}
            onChange={(e) => setActFilter(e.target.value)}
          >
            <option value="">All Verified Acts</option>
            <option value="BNS">Bharatiya Nyaya Sanhita (BNS 2023)</option>
            <option value="BNSS">Bharatiya Nagarik Suraksha Sanhita (BNSS 2023)</option>
            <option value="BSA">Bharatiya Sakshya Adhiniyam (BSA 2023)</option>
            <option value="IT_ACT">Information Technology Act, 2000</option>
            <option value="PMLA">PMLA, 2002</option>
            <option value="TELECOM_ACT">Telecommunications Act, 2023</option>
            <option value="IPC">IPC 1860 (Historical Repealed)</option>
          </select>
          <input
            type="text"
            placeholder="Section (e.g. 66D, 318, 63)"
            value={sectionLookup}
            onChange={(e) => setSectionLookup(e.target.value)}
          />
          <input
            type="text"
            style={{ flex: 1 }}
            placeholder="Keywords (e.g. phishing, electronic records, KYC)"
            value={queryText}
            onChange={(e) => setQueryText(e.target.value)}
          />
          <button type="submit" className="btn-primary">
            Search Provisions
          </button>
        </div>

        <ul style={{ marginTop: "12px", paddingLeft: "18px" }}>
          {searchResults.map((hit) => (
            <li key={hit.provision_id} style={{ marginBottom: "8px" }}>
              <strong>
                {hit.short_name} Sec {hit.section_number} — {hit.heading}
              </strong>{" "}
              <span className="muted">
                [{hit.verification_status} | v{hit.version_identifier}]
              </span>
              <div>{hit.summary_text}</div>
              <small className="muted">
                Source: {hit.official_source_name} ({hit.official_source_url}) • Effective:{" "}
                {hit.effective_from ?? "unknown"}
              </small>{" "}
              <button
                type="button"
                className="btn"
                style={{ marginLeft: "6px" }}
                onClick={() => void handleInspectProvision(hit.provision_id)}
              >
                Versions & Applicability
              </button>
            </li>
          ))}
        </ul>
      </form>

      {selectedDetail && (
        <div className="card">
          <h3 style={{ marginTop: 0 }}>
            {selectedDetail.act_name} — Section {selectedDetail.section_number}
          </h3>
          <div>
            <strong>Applicability ({selectedDetail.applicability.status_label}):</strong>{" "}
            {selectedDetail.applicability.explanation}
          </div>
          <div style={{ marginTop: "6px" }}>
            <strong>All Stored Versions ({selectedDetail.all_versions.length}):</strong>
            <ul>
              {selectedDetail.all_versions.map((v) => (
                <li key={v.id}>
                  <code>{v.version_identifier}</code> ({v.effective_from ?? "?"} to{" "}
                  {v.effective_to ?? "present"}) — {v.verification_status}
                  {v.is_current ? " [CURRENT]" : " [HISTORICAL]"}
                </li>
              ))}
            </ul>
          </div>
        </div>
      )}

      <form className="card" onSubmit={(e) => void handleRequestAdvisory(e)}>
        <h3 style={{ marginTop: 0 }}>Request Case-Linked Legal Reference Advisory</h3>
        <div className="form-grid" style={{ gap: "10px" }}>
          <label>
            <span>Legal Reference Question / Scenario Description</span>
            <input
              type="text"
              value={advisoryQuestion}
              onChange={(e) => setAdvisoryQuestion(e.target.value)}
              placeholder="e.g. Relevant provisions for phishing impersonation and digital CDR admissibility?"
            />
          </label>
          <label>
            <span>Investigator-Selected Facts Requiring Verification (one per line)</span>
            <textarea
              rows={2}
              value={advisoryFacts}
              onChange={(e) => setAdvisoryFacts(e.target.value)}
              placeholder="Verified incident date, disputed UPI transaction, etc."
            />
          </label>
        </div>
        <button type="submit" className="btn-primary" style={{ marginTop: "10px" }}>
          Retrieve Case Legal References
        </button>

        {caseRefs.length > 0 && (
          <div className="stack" style={{ marginTop: "14px" }}>
            {caseRefs.map((ref) => {
              const adv = ref.advisory as Record<string, any>;
              return (
                <article
                  key={ref.id}
                  style={{ border: "1px solid #d5dbe3", borderRadius: "6px", padding: "10px" }}
                >
                  <strong>{String(adv.relevant_provision ?? "")}</strong>{" "}
                  <span className="muted">
                    ({String(adv.text_label ?? "CURATED_SUMMARY")})
                  </span>
                  <p style={{ margin: "4px 0" }}>{String(adv.text_or_summary ?? "")}</p>
                  <div className="muted" style={{ fontSize: "0.84rem" }}>
                    <strong>Basis:</strong> {String(adv.relevance_basis ?? "")}
                  </div>
                  <div className="muted" style={{ fontSize: "0.84rem" }}>
                    <strong>Legal Cell Warning:</strong> {String(adv.legal_cell_warning ?? "")}
                  </div>
                  <div className="toolbar-row" style={{ marginTop: "6px" }}>
                    <span>
                      Review Flag:{" "}
                      <strong>{ref.marked_for_review ? "MARKED_FOR_REVIEW" : "STANDARD"}</strong>
                    </span>
                    {!ref.marked_for_review && (
                      <button
                        type="button"
                        className="btn"
                        onClick={() => void handleMarkReview(ref.id)}
                      >
                        Mark for Legal Cell Review
                      </button>
                    )}
                  </div>
                </article>
              );
            })}
          </div>
        )}
      </form>
    </section>
  );
};
