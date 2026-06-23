import React, { useState } from 'react';

/**
 * UploadForm
 * Renders the file picker, compare-configs checkbox, and submit button.
 * Calls props.onSubmit({ file, compareConfigs }) when the form is submitted.
 */
export default function UploadForm({ onSubmit, loading }) {
  const [file,           setFile]           = useState(null);
  const [compareConfigs, setCompareConfigs] = useState(false);

  const handleSubmit = (e) => {
    e.preventDefault();
    if (!file || loading) return;
    onSubmit({ file, compareConfigs });
  };

  return (
    <form className="card upload-form" onSubmit={handleSubmit}>
      {/* File picker */}
      <label htmlFor="zip-input">BWCE Project ZIP</label>
      <input
        id="zip-input"
        type="file"
        accept=".zip"
        onChange={e => setFile(e.target.files[0] ?? null)}
      />

      {/* Compare configs toggle */}
      <label className="checkbox-row" htmlFor="compare-check">
        <input
          id="compare-check"
          type="checkbox"
          checked={compareConfigs}
          onChange={e => setCompareConfigs(e.target.checked)}
        />
        Enable Config Comparison (cross-environment value diff)
      </label>

      {/* Submit */}
      <button
        type="submit"
        className="btn btn-primary"
        disabled={!file || loading}
      >
        {loading ? 'Validating…' : 'Run Validation'}
      </button>
    </form>
  );
}
