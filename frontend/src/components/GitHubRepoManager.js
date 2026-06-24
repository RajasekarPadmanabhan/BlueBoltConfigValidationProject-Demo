import React, { useState, useEffect, useRef } from 'react';
import { searchRepositories, listRepositories } from '../services/githubApi';

/** Format an ISO timestamp to a human-readable date string. */
function formatDate(iso) {
  if (!iso) return '—';
  try {
    return new Date(iso).toLocaleDateString('en-GB', {
      day:   '2-digit',
      month: 'short',
      year:  'numeric',
    });
  } catch {
    return iso;
  }
}

/** Extract the owner login from a GitHub full_name ("owner/repo"). */
function extractOwner(fullName) {
  if (!fullName) return '—';
  const slash = fullName.indexOf('/');
  return slash >= 0 ? fullName.slice(0, slash) : fullName;
}

export default function GitHubRepoManager() {
  // ── Section 1: Search ────────────────────────────────────────────────────
  const [searchQuery,   setSearchQuery]   = useState('');
  const [searchResults, setSearchResults] = useState(null);  // null = not yet searched
  const [searchedOwner, setSearchedOwner] = useState('');
  const [searchLoading, setSearchLoading] = useState(false);
  const [searchError,   setSearchError]   = useState(null);

  // ── Section 2: Registered repositories ──────────────────────────────────
  const [repos,        setRepos]        = useState(null);  // null = not yet loaded
  const [reposLoading, setReposLoading] = useState(false);
  const [reposError,   setReposError]   = useState(null);

  // ── Transient notification (Clone placeholder) ────────────────────────
  const [notification,       setNotification]       = useState(null);
  const notificationTimerRef = useRef(null);

  // ── Load registered repos on mount ───────────────────────────────────
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { loadRepos(); }, []);

  // Cleanup notification timer on unmount
  useEffect(() => {
    return () => {
      if (notificationTimerRef.current) clearTimeout(notificationTimerRef.current);
    };
  }, []);

  // ── API handlers ──────────────────────────────────────────────────────

  async function loadRepos() {
    setReposLoading(true);
    setReposError(null);
    try {
      const data = await listRepositories();
      setRepos(data.repositories || []);
    } catch (err) {
      setReposError(err.message);
    } finally {
      setReposLoading(false);
    }
  }

  async function handleSearch(e) {
    e.preventDefault();
    const q = searchQuery.trim();
    if (!q) return;

    setSearchLoading(true);
    setSearchError(null);
    setSearchResults(null);
    setSearchedOwner('');

    try {
      const data = await searchRepositories(q);
      setSearchResults(data.repositories || []);
      setSearchedOwner(data.searched_owner || '');
    } catch (err) {
      setSearchError(err.message);
    } finally {
      setSearchLoading(false);
    }
  }

  function handleCloneClick(repo) {
    console.log('[Frontend A] Clone requested for:', repo);
    showNotification('Clone workflow will be available in Frontend B.');
  }

  function showNotification(msg) {
    setNotification(msg);
    if (notificationTimerRef.current) clearTimeout(notificationTimerRef.current);
    notificationTimerRef.current = setTimeout(() => setNotification(null), 4500);
  }

  // ── Render ─────────────────────────────────────────────────────────────
  return (
    <div className="gh-page animate-in">

      {/* ── Transient notification ─────────────────────────────────────── */}
      {notification && (
        <div className="gh-notification" role="status">
          ℹ️ {notification}
        </div>
      )}

      {/* ══════════════════════════════════════════════════════════════════
          SECTION 1 — Search GitHub Repositories
          ══════════════════════════════════════════════════════════════════ */}
      <div className="card">
        <div className="section-title">Search GitHub Repositories</div>

        <form className="gh-search-form" onSubmit={handleSearch}>
          <input
            type="text"
            className="gh-search-input"
            placeholder="Search GitHub repositories…"
            value={searchQuery}
            onChange={e => setSearchQuery(e.target.value)}
            aria-label="Repository search query"
          />
          <button
            type="submit"
            className="btn btn-primary"
            disabled={searchLoading || !searchQuery.trim()}
          >
            {searchLoading ? '⏳ Searching…' : 'Search'}
          </button>
        </form>

        {/* Error state */}
        {searchError && (
          <div className="error-banner" role="alert">{searchError}</div>
        )}

        {/* Loading state */}
        {searchLoading && (
          <p className="loading-msg">⏳ Searching GitHub repositories…</p>
        )}

        {/* Results */}
        {!searchLoading && searchResults !== null && (
          searchResults.length === 0
            ? (
              <p className="empty-state">
                <span>○</span>
                No repositories found for &ldquo;{searchQuery}&rdquo;
                {searchedOwner && ` in ${searchedOwner}`}.
              </p>
            )
            : (
              <>
                <p className="gh-results-meta">
                  {searchResults.length} result{searchResults.length !== 1 ? 's' : ''}
                  {searchedOwner && <> in <strong>{searchedOwner}</strong></>}
                </p>
                <div className="gh-table-wrap">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>Repository</th>
                        <th>Owner</th>
                        <th>Description</th>
                        <th>Visibility</th>
                        <th>Default Branch</th>
                        <th>Last Updated</th>
                        <th>Action</th>
                      </tr>
                    </thead>
                    <tbody>
                      {searchResults.map((repo, i) => (
                        <tr key={repo.full_name || i} className={i % 2 === 1 ? 'row-alt' : ''}>
                          <td>
                            <a
                              href={repo.html_url}
                              target="_blank"
                              rel="noreferrer noopener"
                              className="gh-repo-link"
                            >
                              {repo.name}
                            </a>
                          </td>
                          <td style={{ color: 'var(--text-secondary)' }}>
                            {extractOwner(repo.full_name)}
                          </td>
                          <td className="gh-desc-cell">
                            {repo.description
                              ? repo.description
                              : <span style={{ color: 'var(--text-muted)' }}>—</span>
                            }
                          </td>
                          <td>
                            <span className={`tag ${repo.private ? 'tag-warn' : 'tag-pass'}`}>
                              {repo.private ? '🔒 Private' : '🌐 Public'}
                            </span>
                          </td>
                          <td style={{ color: 'var(--text-muted)' }}>—</td>
                          <td style={{ color: 'var(--text-secondary)', whiteSpace: 'nowrap' }}>
                            {formatDate(repo.updated_at)}
                          </td>
                          <td>
                            <button
                              className="btn btn-ghost"
                              onClick={() => handleCloneClick(repo)}
                              title="Clone workflow available in Frontend B"
                            >
                              Clone
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </>
            )
        )}

        {/* Initial state — no search submitted yet */}
        {!searchLoading && searchResults === null && !searchError && (
          <p className="empty-state">
            <span>○</span>
            Enter a search term above and click <strong>Search</strong> to discover repositories.
          </p>
        )}
      </div>

      {/* ══════════════════════════════════════════════════════════════════
          SECTION 2 — Registered Repositories
          ══════════════════════════════════════════════════════════════════ */}
      <div className="card">
        <div className="gh-section-header">
          <div>
            <div className="section-title" style={{ marginBottom: 0, borderBottom: 'none', paddingBottom: 0 }}>
              Registered Repositories
            </div>
            <p className="gh-section-subtitle">
              Repositories registered or cloned through this tool
            </p>
          </div>
          <button
            className="btn btn-ghost"
            onClick={loadRepos}
            disabled={reposLoading}
            aria-label="Refresh repository list"
          >
            {reposLoading ? '⏳ Refreshing…' : '↻ Refresh'}
          </button>
        </div>

        {/* Error state */}
        {reposError && (
          <div className="error-banner" role="alert">{reposError}</div>
        )}

        {/* Loading state */}
        {reposLoading && (
          <p className="loading-msg">⏳ Loading repositories…</p>
        )}

        {/* Repository list */}
        {!reposLoading && repos !== null && (
          repos.length === 0
            ? (
              <p className="empty-state">
                <span>○</span>
                No repositories registered. Clone or register a repository to get started.
              </p>
            )
            : (
              <div className="gh-table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Name</th>
                      <th>Source</th>
                      <th>Current Branch</th>
                      <th>Remote URL</th>
                      <th>Registered</th>
                      <th>Last Validated</th>
                    </tr>
                  </thead>
                  <tbody>
                    {repos.map((repo, i) => (
                      <tr key={repo.id} className={i % 2 === 1 ? 'row-alt' : ''}>
                        <td className="gh-repo-name">{repo.name}</td>
                        <td>
                          <span className={`tag ${repo.source === 'cloned' ? 'tag-info' : 'tag-pass'}`}>
                            {repo.source}
                          </span>
                        </td>
                        <td style={{ color: 'var(--text-muted)' }}>
                          {repo.current_branch || '—'}
                        </td>
                        <td className="gh-url-cell">
                          {repo.remote_url
                            ? (
                              <a
                                href={repo.remote_url}
                                target="_blank"
                                rel="noreferrer noopener"
                                className="gh-repo-link"
                                title={repo.remote_url}
                              >
                                {repo.remote_url}
                              </a>
                            )
                            : <span style={{ color: 'var(--text-muted)' }}>—</span>
                          }
                        </td>
                        <td style={{ color: 'var(--text-secondary)', whiteSpace: 'nowrap' }}>
                          {formatDate(repo.registered_at)}
                        </td>
                        <td style={{ whiteSpace: 'nowrap' }}>
                          {repo.last_validated_at
                            ? <span style={{ color: 'var(--pass-color)' }}>{formatDate(repo.last_validated_at)}</span>
                            : <span style={{ color: 'var(--text-muted)' }}>Never</span>
                          }
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )
        )}
      </div>

    </div>
  );
}
