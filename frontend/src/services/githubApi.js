/**
 * GitHub integration API service.
 *
 * All HTTP calls to the backend GitHub endpoints live here.
 * UI components must NOT call fetch() directly — they import from this module.
 *
 * Base URL mirrors the existing API_URL constant in App.js.
 * Add new endpoint functions here when Frontend B extends this module.
 */

const BASE_URL = 'http://localhost:8001';

/**
 * Search GitHub repositories by keyword within the configured organisation.
 *
 * @param {string} query - Search term (application name or keyword)
 * @returns {Promise<{repositories: Array, query: string, searched_owner: string}>}
 * @throws {Error} with user-facing message on HTTP or network failure
 */
export async function searchRepositories(query) {
  const url = `${BASE_URL}/github/search?q=${encodeURIComponent(query)}`;

  let res, data;
  try {
    res  = await fetch(url);
    data = await res.json();
  } catch (err) {
    throw new Error(`Search failed: ${err.message}`);
  }

  if (!res.ok) {
    throw new Error(data.detail || 'GitHub repository search failed.');
  }

  return data; // { repositories, query, searched_owner }
}

/**
 * List all repositories currently registered in the local registry.
 *
 * @returns {Promise<{repositories: Array}>}
 * @throws {Error} with user-facing message on HTTP or network failure
 */
export async function listRepositories() {
  let res, data;
  try {
    res  = await fetch(`${BASE_URL}/github/repos`);
    data = await res.json();
  } catch (err) {
    throw new Error(`Failed to load repositories: ${err.message}`);
  }

  if (!res.ok) {
    throw new Error(data.detail || 'Failed to load registered repositories.');
  }

  return data; // { repositories }
}
