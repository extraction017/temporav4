import Dialog from './Dialog';
import React, { useEffect, useState } from 'react';
import axios from 'axios';
import { API_BASE_URL, CATEGORY_OPTIONS, PRIORITY_OPTIONS } from '../utils/constants';
import './EventSearch.css';

export default function EventSearch({ onSelectEvent, onSelectTask, onClose }) {
  const [searchQuery, setSearchQuery] = useState('');
  const [selectedCategories, setSelectedCategories] = useState([]);
  const [selectedPriorities, setSelectedPriorities] = useState([]);
  const [searchResults, setSearchResults] = useState([]);
  const [moreResults, setMoreResults] = useState(false);
  const [isSearching, setIsSearching] = useState(false);
  const [searchError, setSearchError] = useState(null);
  const [retryToken, setRetryToken] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    const query = searchQuery.trim();

    if (!query && selectedCategories.length === 0 && selectedPriorities.length === 0) {
      setSearchResults([]);
      setMoreResults(false);
      setSearchError(null);
      setIsSearching(false);
      return () => controller.abort();
    }

    const timer = setTimeout(async () => {
      const params = new URLSearchParams();
      params.set('summary', '1');
      if (query) params.append('q', query);
      selectedCategories.forEach(category => params.append('category', category));
      selectedPriorities.forEach(priority => params.append('priority', priority));

      setIsSearching(true);
      setSearchError(null);

      try {
        const response = await axios.get(`${API_BASE_URL}/events/search?${params.toString()}`, {
          signal: controller.signal,
        });

        if (response.data.success !== true || !Array.isArray(response.data.events) || !Array.isArray(response.data.tasks)) {
          throw new Error('The search response was invalid.');
        }

        if (controller.signal.aborted) return;
        const { events, tasks, more_results } = response.data;
        setSearchResults([...tasks.map(task => ({ ...task, isTask: true })), ...events.filter(event => !event.task_id)]);
        setMoreResults(more_results);
      } catch {
        if (controller.signal.aborted) return;
        setSearchResults([]);
        setSearchError('Search could not be completed. Check your connection and try again.');
      } finally {
        if (!controller.signal.aborted) setIsSearching(false);
      }
    }, 300);

    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [searchQuery, selectedCategories, selectedPriorities, retryToken]);

  const toggleCategory = category => {
    setSelectedCategories(current => (
      current.includes(category)
        ? current.filter(value => value !== category)
        : [...current, category]
    ));
  };

  const togglePriority = priority => {
    setSelectedPriorities(current => (
      current.includes(priority)
        ? current.filter(value => value !== priority)
        : [...current, priority]
    ));
  };

  const clearFilters = () => {
    setSearchQuery('');
    setSelectedCategories([]);
    setSelectedPriorities([]);
    setSearchResults([]);
    setMoreResults(false);
    setSearchError(null);
  };

  const hasFilters = Boolean(
    searchQuery.trim() || selectedCategories.length || selectedPriorities.length,
  );

  return (
    <Dialog title="Search calendar and tasks" onClose={onClose}>
        <div className="dialog-body search-body">
        <div className="search-input-container">
          <label className="search-label" htmlFor="event-search-query">Search by title or notes</label>
          <input
            id="event-search-query"
            type="search"
            className="search-input"
            placeholder="Search by title or notes..."
            value={searchQuery}
            maxLength={200}
            onChange={event => setSearchQuery(event.target.value)}
            data-dialog-focus
          />
          {isSearching && <span className="search-spinner" role="status">Searching…</span>}
        </div>

        <details className="search-filters">
          <summary>Filters</summary>
        <div className="filter-section">
          <h3>Categories</h3>
          <div className="filter-chips">
            {CATEGORY_OPTIONS.map(category => (
              <button
                key={category.value}
                type="button"
                className={`filter-chip ${selectedCategories.includes(category.value) ? 'active' : ''}`}
                aria-pressed={selectedCategories.includes(category.value)}
                onClick={() => toggleCategory(category.value)}
              >
                {category.label}
              </button>
            ))}
          </div>
        </div>

        <div className="filter-section">
          <h3>Priorities</h3>
          <div className="filter-chips">
            {PRIORITY_OPTIONS.map(priority => (
              <button
                key={priority.value}
                type="button"
                className={`filter-chip priority-${priority.value} ${selectedPriorities.includes(priority.value) ? 'active' : ''}`}
                aria-pressed={selectedPriorities.includes(priority.value)}
                onClick={() => togglePriority(priority.value)}
              >
                {priority.label}
              </button>
            ))}
          </div>
        </div>

        {hasFilters && (
          <button type="button" className="clear-filters-button" onClick={clearFilters}>
            Clear filters
          </button>
        )}

        </details>
        <div className="search-results">
          <h3>Results <span>({searchResults.length})</span></h3>
          {searchError ? (
            <div className="search-error" role="alert">
              <p>{searchError}</p>
              <button type="button" onClick={() => setRetryToken(value => value + 1)}>Retry search</button>
            </div>
          ) : isSearching ? (
            <p className="no-results" role="status">Searching calendar and tasks…</p>
          ) : searchResults.length === 0 ? (
            <p className="no-results">
              {hasFilters ? 'No results match these filters.' : 'Enter a search term or select a filter.'}
            </p>
          ) : (
            <div className="results-list">
              {searchResults.map(event => (
                <button
                  type="button"
                  key={`${event.isTask ? 'task' : 'event'}-${event.id}`}
                  className="result-item"
                  onClick={() => event.isTask ? onSelectTask(event.id) : onSelectEvent(event)}
                >
                  <span className="result-header">
                    <span className="result-title">{event.title}</span>
                    {event.priority && (
                      <span className={`result-priority priority-${event.priority}`}>
                        {event.priority}
                      </span>
                    )}
                  </span>
                  <span className="result-details">
                    {event.category && <span className="result-category">{event.category}</span>}
                    {event.isTask ? <span className="result-time">Task · {event.status}</span> : <time className="result-time" dateTime={event.start}>
                      {new Date(`${event.start.slice(0, 19)}Z`).toLocaleString(undefined, {
                        timeZone: 'UTC',
                        month: 'short',
                        day: 'numeric',
                        hour: '2-digit',
                        minute: '2-digit',
                        hourCycle: 'h23',
                      })}
                    </time>}
                  </span>
                  {event.notes && <span className="result-notes">{event.notes}</span>}
                  {event.locked && <span className="result-locked">Locked</span>}
                </button>
              ))}
              {moreResults && <p className="no-results">Refine your search to see more results.</p>}
            </div>
          )}
        </div>
        </div>
    </Dialog>
  );
}
