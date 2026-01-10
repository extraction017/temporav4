import React, { useState, useEffect } from 'react';
import axios from 'axios';
import { API_BASE_URL, CATEGORY_OPTIONS, PRIORITY_OPTIONS } from '../utils/constants';
import './EventSearch.css';

export default function EventSearch({ onSearchResults, onClose }) {
  const [searchQuery, setSearchQuery] = useState('');
  const [selectedCategories, setSelectedCategories] = useState([]);
  const [selectedPriorities, setSelectedPriorities] = useState([]);
  const [searchResults, setSearchResults] = useState([]);
  const [isSearching, setIsSearching] = useState(false);
  const [debounceTimer, setDebounceTimer] = useState(null);

  // Debounced search effect
  useEffect(() => {
    // Clear previous timer
    if (debounceTimer) {
      clearTimeout(debounceTimer);
    }

    // Set new timer for debounced search
    const timer = setTimeout(() => {
      performSearch();
    }, 300); // 300ms debounce

    setDebounceTimer(timer);

    // Cleanup
    return () => {
      if (timer) clearTimeout(timer);
    };
  }, [searchQuery, selectedCategories, selectedPriorities]);

  const performSearch = async () => {
    // Don't search if no filters applied
    if (!searchQuery && selectedCategories.length === 0 && selectedPriorities.length === 0) {
      setSearchResults([]);
      onSearchResults([]);
      return;
    }

    setIsSearching(true);

    try {
      // Build query parameters
      const params = new URLSearchParams();
      
      if (searchQuery) {
        params.append('q', searchQuery);
      }
      
      if (selectedCategories.length > 0) {
        selectedCategories.forEach(cat => params.append('category', cat));
      }
      
      if (selectedPriorities.length > 0) {
        selectedPriorities.forEach(pri => params.append('priority', pri));
      }

      const response = await axios.get(`${API_BASE_URL}/events/search?${params.toString()}`);
      
      if (response.data.success) {
        setSearchResults(response.data.events);
        onSearchResults(response.data.events);
      }
    } catch (error) {
      console.error('Search error:', error);
      setSearchResults([]);
      onSearchResults([]);
    } finally {
      setIsSearching(false);
    }
  };

  const toggleCategory = (category) => {
    setSelectedCategories(prev => 
      prev.includes(category)
        ? prev.filter(c => c !== category)
        : [...prev, category]
    );
  };

  const togglePriority = (priority) => {
    setSelectedPriorities(prev =>
      prev.includes(priority)
        ? prev.filter(p => p !== priority)
        : [...prev, priority]
    );
  };

  const clearFilters = () => {
    setSearchQuery('');
    setSelectedCategories([]);
    setSelectedPriorities([]);
    setSearchResults([]);
    onSearchResults([]);
  };

  return (
    <div className="event-search-overlay" onClick={onClose}>
      <div className="event-search-panel" onClick={(e) => e.stopPropagation()}>
        <div className="search-header">
          <h2>🔍 Search Events</h2>
          <button className="close-button" onClick={onClose}>✕</button>
        </div>

        {/* Search Input */}
        <div className="search-input-container">
          <input
            type="text"
            className="search-input"
            placeholder="Search by title or notes..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            autoFocus
          />
          {isSearching && <span className="search-spinner">⏳</span>}
        </div>

        {/* Category Filters */}
        <div className="filter-section">
          <h3>Categories</h3>
          <div className="filter-chips">
            {CATEGORY_OPTIONS.map(category => (
              <button
                key={category.value}
                className={`filter-chip ${selectedCategories.includes(category.value) ? 'active' : ''}`}
                onClick={() => toggleCategory(category.value)}
              >
                {category.label}
              </button>
            ))}
          </div>
        </div>

        {/* Priority Filters */}
        <div className="filter-section">
          <h3>Priorities</h3>
          <div className="filter-chips">
            {PRIORITY_OPTIONS.map(priority => (
              <button
                key={priority.value}
                className={`filter-chip priority-${priority.value} ${selectedPriorities.includes(priority.value) ? 'active' : ''}`}
                onClick={() => togglePriority(priority.value)}
              >
                {priority.label}
              </button>
            ))}
          </div>
        </div>

        {/* Clear Filters Button */}
        {(searchQuery || selectedCategories.length > 0 || selectedPriorities.length > 0) && (
          <button className="clear-filters-button" onClick={clearFilters}>
            Clear All Filters
          </button>
        )}

        {/* Search Results */}
        <div className="search-results">
          <h3>Results ({searchResults.length})</h3>
          {searchResults.length === 0 ? (
            <p className="no-results">
              {(searchQuery || selectedCategories.length > 0 || selectedPriorities.length > 0)
                ? 'No events found matching your criteria'
                : 'Enter search terms or select filters to begin'}
            </p>
          ) : (
            <div className="results-list">
              {searchResults.map(event => (
                <div key={event.id} className="result-item" data-category={event.category}>
                  <div className="result-header">
                    <span className="result-title">{event.title}</span>
                    <span className={`result-priority priority-${event.priority}`}>
                      {event.priority}
                    </span>
                  </div>
                  <div className="result-details">
                    <span className="result-category">{event.category}</span>
                    <span className="result-time">
                      {new Date(event.start).toLocaleString('en-US', {
                        month: 'short',
                        day: 'numeric',
                        hour: '2-digit',
                        minute: '2-digit'
                      })}
                    </span>
                  </div>
                  {event.notes && (
                    <p className="result-notes">{event.notes}</p>
                  )}
                  {event.locked && <span className="result-locked">🔒 Locked</span>}
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
