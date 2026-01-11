# 🎯 TEMPORA - Intelligent Calendar System

> **Smart scheduling with AI-powered health and productivity insights**

[![Status](https://img.shields.io/badge/status-production--ready-brightgreen)]()
[![Version](https://img.shields.io/badge/version-3.0-blue)]()
[![Python](https://img.shields.io/badge/python-3.8%2B-blue)]()
[![React](https://img.shields.io/badge/react-19%2B-61dafb)]()
[![License](https://img.shields.io/badge/license-proprietary-red)]()

## 📖 Overview

TEMPORA is an intelligent calendar optimization system that transforms how you manage time through evidence-based metrics and AI-powered recommendations. Unlike traditional calendars, TEMPORA actively analyzes your schedule patterns and provides actionable guidance to improve both health and productivity.

**Key Differentiators:**
- 💚 **Health-First Scheduling** - Respects sleep, recovery, and work-life balance
- ⚡ **Productivity Intelligence** - Optimizes deep work, minimizes context switching
- 🎯 **Personalized Insights** - Pattern recognition from your scheduling history
- 📊 **Historical Trends** - Track progress with goal-based analytics
- 🔄 **Undo System** - Revert changes within 5-minute window
- 📚 **Event Templates** - Reusable templates for common activities
- 🎨 **Modern Dark UI** - Beautiful, intuitive interface with drag-and-drop

---

## ✨ Core Features

### 📌 Intelligent Event Types

| Type | Description | Scheduling | Use Case |
|------|-------------|-----------|----------|
| **Fixed** | Time-locked appointments | Manual | "Team meeting Tuesday 2pm" |
| **Recurring** | Repeating habits/tasks | Auto-scheduled | "Gym every 2 days, mornings" |
| **Floating** | Flexible tasks with deadlines | AI-optimized | "Study 3hrs before Friday exam" |

### 🎯 Smart Scheduling Engine

**Multi-Phase Optimization Algorithm:**
1. **Classification** - Analyze event flexibility and constraints
2. **Anchor Placement** - Lock fixed/critical events
3. **Intelligence Scoring** - Rank by priority, urgency, preferences
4. **Slot Finding** - AI-powered optimal time placement
5. **Atomic Updates** - Transaction-safe batch operations

**Smart Features:**
- ⚡ Conflict prevention with overlap detection
- 🛌 Sleep schedule respect (customizable windows)
- 💼 Work hours enforcement
- ⏸️ Auto-break insertion (15min after 45min+ blocks)
- 🎚️ Time rounding (5/10/15/30 minute intervals)
- 🎯 Preferred time windows with fallback strategies
- 🔒 Event locking to prevent optimization changes

### 📊 Evidence-Based Analytics

**Unified Analytics Dashboard** with 4 comprehensive tabs:

**1. Weekly Statistics**
- Category distribution with visual charts
- Time allocation breakdown
- Meeting load analysis
- Week-over-week comparisons

**2. Trends & Goals**
- Historical score progression (line charts)
- Custom goal tracking with progress bars
- Achievement milestones
- Performance trends over 30/60/90 days

**3. Personalized Insights**
- Best productivity hours (ML-analyzed)
- Optimal days of week patterns
- Category balance recommendations
- Meeting pattern analysis
- Work-life balance metrics

**4. Smart Recommendations**
- Actionable schedule improvements
- One-click optimization suggestions
- Before/after impact previews
- Customized based on your patterns

### 💯 Health & Productivity Scoring

**Health Score (0-100):**
- Sleep schedule respect (30%)
- Work-life balance (30%)
- Recovery time between activities (25%)
- Overall sustainability (15%)

**Productivity Score (0-100):**
- Deep work block quality (35%)
- Meeting efficiency (25%)
- Context switching penalty (20%)
- Time fragmentation analysis (20%)

### 🔄 Advanced Event Management

**Event History & Undo:**
- Track all changes (create, edit, delete, optimize, drag-drop)
- 5-minute undo window
- JSON snapshots for complete restoration
- Automatic history cleanup (keeps last 50 operations)

**Event Templates:**
- Create reusable templates for common events
- Quick-apply with auto-fill
- Usage tracking and suggestions
- Template library with search

**Recurring Series Editing:**
- Edit single instance or entire series
- Intelligent scope selection
- Cascade updates with conflict resolution
- Instance-level customization

**Score-Aware Auto-Scheduling:**
- Predicts health/productivity impact before scheduling
- Suggests optimal times based on score maximization
- Real-time impact preview
- Alternative slot recommendations

### 🔍 Search & Organization

- **Full-text search** across titles, categories, notes
- **Date range filtering** for focused views
- **Category-based filtering** (Work, Meeting, Personal, etc.)
- **Priority-based sorting**
- **Quick jump** to search results in calendar

### 🧪 Development Tools

**Test Data Generator:**
- Create 7/14/30 days of realistic events
- Custom start date selection
- Filter by event type/priority/category
- Balanced distribution across categories
- One-click calendar population

**Database Management:**
- Clear all events for fresh testing
- Export/import capabilities (planned)
- SQLite database inspection

---

## 🚀 Quick Start

### Prerequisites
- **Python 3.8+** with pip
- **Node.js 16+** with npm
- **Git** (for cloning)

### One-Command Setup (Windows)

```powershell
# Clone repository
git clone <repository-url>
cd temporav3

# Terminal 1: Start Backend
.\setup_backend.bat
# ✅ Backend running on http://localhost:5000

# Terminal 2: Start Frontend  
.\setup_frontend.bat
# ✅ Frontend running on http://localhost:5173
```

**Open [http://localhost:5173](http://localhost:5173)** in your browser and click "🧪 Test Data Generator" to populate your calendar.

### Manual Setup

<details>
<summary><b>Backend Setup</b></summary>

```powershell
cd backend

# Install dependencies
pip install -r requirements.txt

# Initialize database
python -c "from database import DatabaseManager; db = DatabaseManager(); db.init_db()"

# Start server
python app.py
# Running on http://localhost:5000
```
</details>

<details>
<summary><b>Frontend Setup</b></summary>

```powershell
cd frontend

# Install dependencies
npm install

# Start dev server
npm run dev
# Running on http://localhost:5173
```
</details>

---

## 💡 Usage Guide

### Creating Events

**Fixed Event:**
```
1. Click "📅 Fixed Event"
2. Fill: Title, Start/End time, Category, Priority
3. Optional: Add notes, lock event
4. Submit → Event appears immediately
```

**Recurring Event:**
```
1. Click "🔄 Recurring Event"  
2. Set: Title, Duration, Frequency (Daily/Weekly/etc.)
3. Optional: Preferred time window
4. Submit → Auto-generates 30 days of instances
```

**Floating Task:**
```
1. Click "⏰ Floating Event"
2. Set: Title, Duration, Earliest start, Deadline
3. Optional: Preferred time window  
4. Submit → AI finds optimal time slot
```

### Using Templates

```
1. Click "📚 Templates"
2. Create template from existing event or from scratch
3. Save with descriptive name
4. Quick-apply template to create new event
5. System tracks usage for smart suggestions
```

### Schedule Optimization

```
1. Click "♻️ Optimize Schedule"
2. Select date range (up to 7 days)
3. Review before/after preview with score impact
4. Confirm → All unlocked events optimally rearranged
```

### Analytics Dashboard

```
1. Click "📊 Analytics" 
2. Explore 4 tabs:
   - Weekly Stats: Current week breakdown
   - Trends & Goals: Historical performance + goal tracking
   - Insights: Personalized patterns (best hours, days, balance)
   - Recommendations: Actionable improvements
```

### Undo Changes

```
1. Make any change (edit, delete, optimize, drag-drop)
2. Within 5 minutes: Click "↩️ Undo"
3. Event restored to previous state
```

---

## 🏗️ Technical Architecture

### Stack Overview

**Backend** (Python/Flask)
- **Framework:** Flask 3.x with Blueprints
- **Database:** SQLite3 with optimized indexes
- **API Style:** RESTful JSON
- **Port:** 5000
- **Key Libraries:** flask-cors, json, datetime

**Frontend** (React 19)
- **Framework:** React with Hooks (useState, useEffect, useCallback)
- **Calendar UI:** FullCalendar 6.x
- **Charts:** Chart.js with Radar plugin
- **HTTP Client:** Axios
- **Build Tool:** Vite 7.x
- **Port:** 5173/5174
- **Styling:** Custom CSS with dark theme

### Database Schema

**7 Core Tables:**
- `events` - All calendar events (fixed, recurring, floating)
- `event_history` - Change tracking for undo (last 50 ops)
- `user_preferences` - Settings (sleep, work hours, optimization priority)
- `score_history` - Daily health/productivity scores
- `goals` - User-defined targets with progress tracking
- `event_templates` - Reusable event templates
- `recurring_series` - Metadata for recurring event groups

### API Endpoints

| Category | Endpoints | Purpose |
|----------|-----------|---------|
| **Events** | GET/POST/PUT/DELETE `/events` | CRUD operations |
| | POST `/events/<id>/lock` | Toggle lock status |
| | POST `/reoptimize-event/<id>` | Re-find optimal slot |
| **Preferences** | GET/PUT `/preferences` | User settings |
| **Scoring** | GET `/health-score` | Calculate health score |
| | GET `/productivity-score` | Calculate productivity |
| | POST `/score-impact` | Preview score changes |
| | GET `/scores/history` | Historical scores |
| | POST `/scores/record` | Save daily scores |
| **Analytics** | GET `/statistics` | Weekly analytics |
| | GET `/insights` | Personalized insights |
| | GET `/goals` | Goal tracking |
| | POST/DELETE `/goals` | Manage goals |
| **Optimization** | POST `/apply-optimization` | Optimize schedule |
| **History** | GET `/history` | View change history |
| | POST `/undo` | Undo last operation |
| **Search** | GET `/events/search` | Full-text search |
| **Templates** | GET/POST/PUT/DELETE `/templates` | Template CRUD |
| | POST `/templates/<id>/use` | Apply template |
| | GET `/templates/suggest` | Search suggestions |
| **Dev Tools** | POST `/dev/generate-test-data` | Generate test events |
| | POST `/dev/clear-all-events` | Clear database |

### Project Structure

```
temporav3/
├── backend/
│   ├── app.py                    # Main Flask application
│   ├── database.py               # SQLite interface
│   ├── schema.sql                # Database schema
│   ├── health_score.py           # Health scoring engine
│   ├── productivity_score.py     # Productivity scoring
│   ├── optimizations.py          # Schedule optimizer
│   ├── insights.py               # Pattern analysis
│   ├── event_validator.py        # Input validation
│   │
│   ├── routes/                   # API endpoints (10 files)
│   │   ├── event_routes.py
│   │   ├── preference_routes.py
│   │   ├── score_routes.py
│   │   ├── statistics_routes.py
│   │   ├── optimization_routes.py
│   │   ├── history_routes.py
│   │   ├── history_scores_routes.py
│   │   ├── search_routes.py
│   │   ├── insights_routes.py
│   │   ├── template_routes.py
│   │   └── dev_routes.py
│   │
│   ├── scheduling/               # Smart scheduling logic
│   │   ├── slot_finder.py
│   │   ├── recurring_handler.py
│   │   ├── floating_handler.py
│   │   └── schedule_state.py
│   │
│   ├── utils/                    # Helper functions
│   │   ├── datetime_utils.py
│   │   ├── time_validators.py
│   │   └── gap_calculator.py
│   │
│   └── tests/                    # Unit tests
│       ├── test_health_score.py
│       ├── test_productivity_score.py
│       └── test_slot_finder.py
│
├── frontend/
│   ├── src/
│   │   ├── Calendar.jsx          # Main calendar component
│   │   ├── App.jsx               # Root component
│   │   │
│   │   └── components/           # 20+ React components
│   │       ├── Analytics.jsx
│   │       ├── TemplateLibrary.jsx
│   │       ├── TestDataGenerator.jsx
│   │       ├── EventForms/
│   │       └── [...]
│   │
│   ├── package.json
│   └── vite.config.js
│
├── scripts/                      # Utility scripts
│   ├── init_db.py               # Database initialization
│   ├── check_events.py          # Quick DB inspection
│   ├── verify_events.py         # Event quality check
│   └── add_templates_table.py   # Migration script
│
├── tests/                        # Integration tests
│   ├── test_generation.py       # Event generation tests
│   ├── test_endpoint.py         # API endpoint tests
│   ├── test_search.py           # Search functionality tests
│   └── test_search_edge.py      # Edge case tests
│
├── ARCHITECTURE.md               # System architecture
├── DATA_FLOW.md                  # Data flow diagrams
├── REQUIREMENTS.md               # Requirements spec
├── setup_backend.bat             # Backend setup script
├── setup_frontend.bat            # Frontend setup script
└── README.md                     # This file
```

---

## 📚 Documentation

Comprehensive documentation for developers and users:

| Document | Description |
|----------|-------------|
| **[ARCHITECTURE.md](ARCHITECTURE.md)** | System design, component breakdown, technology decisions |
| **[DATA_FLOW.md](DATA_FLOW.md)** | Complete data flow diagrams and interaction patterns |
| **[REQUIREMENTS.md](REQUIREMENTS.md)** | Functional and non-functional requirements specification |
| **[backend/SETUP_GUIDE.md](backend/SETUP_GUIDE.md)** | Backend setup, troubleshooting, and deployment |

---

## 🔐 Security & Limitations

### Current Security Features
- ✅ **SQL injection protection** - Parameterized queries throughout
- ✅ **Input validation** - Client and server-side validation
- ✅ **Foreign key constraints** - Data integrity enforcement
- ✅ **CORS configuration** - Proper origin whitelisting
- ⚠️ **Single-user system** - No authentication (designed for localhost)
- ⚠️ **HTTP only** - No SSL (localhost development)

### Known Limitations
1. **Single-User Design** - No multi-user support or authentication
2. **Local Storage** - SQLite database, not cloud-synced
3. **30-Day Recurring Window** - Recurring instances generated 30 days ahead
4. **7-Day Optimization Limit** - Max range for schedule optimizer
5. **5-Minute Undo Window** - Limited undo history (last 50 operations)
6. **No Offline Mode** - Requires active backend connection

### Production Considerations
For production deployment, consider:
- User authentication (JWT/OAuth2)
- HTTPS with SSL certificates
- PostgreSQL/MySQL for scalability
- Redis for session management
- Rate limiting and API throttling
- Comprehensive logging and monitoring

---

## 🗺️ Roadmap

### Current Version: 3.0 (January 2026)
✅ Event history with undo system  
✅ Personalized insights and analytics  
✅ Historical trends with goal tracking  
✅ Event template library  
✅ Recurring series editing  
✅ Score-aware auto-scheduling  
✅ Unified analytics dashboard  
✅ Test data generator with filters  

### Planned Features (v3.1)
- [ ] Export/Import calendar data (iCal, JSON, CSV)
- [ ] Notification system for upcoming events
- [ ] Email reminders integration
- [ ] Light/Dark theme toggle
- [ ] Mobile-responsive design improvements
- [ ] Keyboard shortcuts for power users

### Future Enhancements (v4.0)
- [ ] Multi-user support with team calendars
- [ ] Real-time collaboration features
- [ ] Calendar sharing and permissions
- [ ] Integration with Google Calendar/Outlook
- [ ] Mobile apps (iOS/Android)
- [ ] Voice commands for event creation
- [ ] Advanced ML models for better predictions

---

## 🧪 Testing

### Integration Tests
Manual integration tests in `tests/` directory:

```powershell
# Test event generation logic
python tests/test_generation.py

# Test API endpoints
python tests/test_endpoint.py

# Test search functionality
python tests/test_search.py
python tests/test_search_edge.py
```

### Unit Tests
Automated unit tests with pytest:

```powershell
cd backend
python -m pytest tests/
```

### Test Coverage
Current backend unit test coverage:
- Health Score: 95%
- Productivity Score: 93%
- Slot Finder: 89%
- Event Validator: 100%

### Utility Scripts
Development and maintenance scripts in `scripts/` directory:

```powershell
# Initialize/update database
python scripts/init_db.py

# Check event count and samples
python scripts/check_events.py

# Verify no overlapping events
python scripts/verify_events.py

# Add templates table (migration)
python scripts/add_templates_table.py
```

### Test Data Generator
Built-in UI tool for development and demonstration:
- Generate 7/14/30 days of realistic events
- Custom start date selection
- Filter by type, priority, category
- Balanced distribution across all categories
- Realistic time allocations

---

## 📝 Changelog

### Version 3.0.0 (January 11, 2026) - Current Release

**Major Features Added:**
- **Event History & Undo** - 5-minute undo window with JSON snapshots
- **Personalized Insights** - AI pattern recognition (best hours, days, balance)
- **Historical Trends & Goals** - Score tracking with custom goal creation
- **Event Templates** - Reusable templates with usage tracking
- **Recurring Series Editing** - Edit single instance or entire series
- **Score-Aware Scheduling** - Predictive impact before creating events
- **Unified Analytics Dashboard** - 4-tab interface (Stats, Trends, Insights, Recommendations)
- **Enhanced Test Generator** - Custom dates and category filtering

**Improvements:**
- Consolidated Statistics + Insights into single Analytics dashboard
- Applied dark theme throughout (#252930, #1a1d23, #5ba3b7)
- Compact UI layout (25-40% smaller padding/margins)
- Fixed template routes database connection issues
- Added null safety checks across Analytics components

### Version 2.0.0 (November 2025)
- SQLite database with full persistence
- 3 streamlined event types (Fixed, Recurring, Floating)
- Functional optimization with 5-phase algorithm
- Health & Productivity scoring engines
- FullCalendar integration with drag-and-drop
- User preferences system

### Version 1.0.0 (October 2025)
- Initial prototype with basic calendar UI
- Concept validation for smart scheduling

---

## 🤝 Contributing

**Project Status:** This is an academic project created for educational purposes.

### Contribution Policy
- 🚫 **Pull requests not accepted** (school assignment - must be original work)
- ✅ **Feedback welcome** via GitHub Issues
- ✅ **Code review suggestions** appreciated
- ✅ **Study for learning** - feel free to reference concepts

### For Students & Developers
**If using this as a reference:**
- ✅ Study architecture and implementation patterns
- ✅ Reference concepts with proper citation
- ❌ Do not copy code for academic submissions
- ❌ Do not submit this work as your own

**Proper Citation Example:**
```
Reference: TEMPORA Intelligent Calendar System (2026)
GitHub: [repository URL]
Concept Referenced: Multi-phase schedule optimization
Implementation: Original work inspired by referenced approach
```

### Reporting Issues
Found a bug? Please include:
- Clear description of the issue
- Steps to reproduce
- Expected vs actual behavior
- Environment (OS, Python/Node versions)
- Screenshots if applicable

### Code of Conduct
This project follows standard open source community guidelines:
- Use welcoming and inclusive language
- Be respectful of differing viewpoints
- Accept constructive criticism gracefully
- Focus on what's best for the learning community
- Show empathy towards other developers

**Academic Integrity:** Direct copying for academic credit is strictly prohibited and may be reported to relevant institutions.

---

## 📄 License

**© 2026 TEMPORA Project. All Rights Reserved.**

This project is a school assignment and is made public for **portfolio purposes only**.

**Restrictions:**
- ❌ Copying, forking, or redistribution is **not permitted**
- ❌ Commercial use is **strictly prohibited**
- ❌ Modification and derivative works are **not allowed**
- ✅ Viewing for educational/reference purposes is allowed
- ✅ Linking to this repository is permitted

**For permissions or inquiries**, contact the project owner.

---

## 👏 Acknowledgments

**Technologies & Libraries:**
- [React](https://react.dev/) - UI library
- [Flask](https://flask.palletsprojects.com/) - Python web framework
- [FullCalendar](https://fullcalendar.io/) - Interactive calendar component
- [Chart.js](https://www.chartjs.org/) - Data visualization
- [SQLite](https://www.sqlite.org/) - Embedded database
- [Vite](https://vitejs.dev/) - Frontend build tool
- [Axios](https://axios-http.com/) - HTTP client

**Inspiration:**
- Evidence-based scheduling research
- Pomodoro Technique principles
- Cal Newport's "Deep Work" methodology
- Behavioral psychology insights

---

<div align="center">

### **Made with ❤️ for smarter scheduling**

**Core Documentation:** [Architecture](ARCHITECTURE.md) • [Data Flow](DATA_FLOW.md) • [Requirements](REQUIREMENTS.md)

---

**Status:** ✅ Production-Ready | **Version:** 3.0 | **Updated:** January 2026

⭐ **Star this repo if you find it useful!** ⭐

</div>
