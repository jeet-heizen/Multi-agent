"use client";

import { useState } from "react";
import Papa from "papaparse";

type Row = {
  runId: string;
  evaluationScore: string;
  reason: string;
  diagnosisCategory: string;
  diagnosisSeverity: string;
  diagnosisIssue: string;
  diagnosisFix: string;
  intent: string;
  desiredBehavior: string;
  observedBehavior: string;
  errorLogs: string;
  runLog: string;
};

export default function EvaluationsPage() {
  const [data, setData] = useState<Row[]>([]);
  const [open, setOpen] = useState<string | null>(null);

  const handleFileUpload = (file: File) => {
    Papa.parse<Row>(file, {
      header: true,
      skipEmptyLines: true,
      complete: (results) => {
        setData(results.data);
      },
    });
  };

  return (
    <div style={{ padding: 20, maxWidth: 900, margin: "0 auto" }}>
      <h1>Evaluations</h1>

      {/* Upload */}
      <input
        type="file"
        accept=".csv"
        onChange={(e) => {
          const file = e.target.files?.[0];
          if (file) handleFileUpload(file);
        }}
        style={{ marginBottom: 20 }}
      />

      {data.map((row) => {
        const isOpen = open === row.runId;

        return (
          <div
            key={row.runId}
            style={{
              border: "1px solid #ddd",
              borderRadius: 8,
              padding: 12,
              marginBottom: 12,
            }}
          >
            {/* Summary */}
            <div
              onClick={() => setOpen(isOpen ? null : row.runId)}
              style={{
                cursor: "pointer",
                display: "flex",
                justifyContent: "space-between",
              }}
            >
              <div>
                <strong>{row.runId}</strong>
                <div style={{ fontSize: 12, color: "#666" }}>
                  {row.diagnosisCategory} • {row.diagnosisSeverity}
                </div>
              </div>

              <div>Score: {row.evaluationScore}</div>
            </div>

            {/* Expanded */}
            {isOpen && (
              <div style={{ marginTop: 12, fontSize: 14 }}>
                <p><strong>Reason:</strong> {row.reason}</p>
                <p><strong>Issue:</strong> {row.diagnosisIssue}</p>
                <p><strong>Fix:</strong> {row.diagnosisFix}</p>
                <p><strong>Intent:</strong> {row.intent}</p>
                <p><strong>Observed:</strong> {row.observedBehavior}</p>

                {row.errorLogs && row.errorLogs !== "[]" && (
                  <details>
                    <summary>Error Logs</summary>
                    <pre style={{ whiteSpace: "pre-wrap" }}>
                      {row.errorLogs}
                    </pre>
                  </details>
                )}

                <details>
                  <summary>Full Run Log</summary>
                  <pre style={{ whiteSpace: "pre-wrap" }}>
                    {row.runLog}
                  </pre>
                </details>
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}
