# 🎯 TEMPORA - Intelligent Calendar System

> **Smart scheduling with evidence-based health and productivity insights.**

[![Status](https://img.shields.io/badge/status-production--ready-brightgreen)]()
[![Version](https://img.shields.io/badge/version-3.0-blue)]()
[![Python](https://img.shields.io/badge/python-3.8%2B-blue)]()
[![React](https://img.shields.io/badge/react-19%2B-61dafb)]()

---

## 📖 What is TEMPORA?

TEMPORA is an intelligent calendar optimization system that helps you improve your schedule health and productivity through evidence-based metrics and actionable recommendations. Unlike traditional calendars that just display events, TEMPORA:

- 💚 **Measures schedule health** - Sleep respect, work-life balance, recovery time
- ⚡ **Calculates productivity** - Deep work blocks, meeting efficiency, context switching
- 🎯 **Provides recommendations** - Step-by-step guidance to improve your schedule
- 📊 **Tracks progress** - Weekly analytics and historical trends
- 🎨 **Modern interface** - Beautiful dark theme with intuitive design
- 🧪 **Test data generator** - Quickly populate your calendar with realistic events for testing

---

## 📚 Documentation

### Essential Documentation
- 📐 **[ARCHITECTURE.md](ARCHITECTURE.md)** - System architecture diagrams, component breakdown, technology stack
- 📊 **[DATA_FLOW.md](DATA_FLOW.md)** - Complete data flow diagrams showing UI interactions and backend processing
- ✅ **[REQUIREMENTS.md](REQUIREMENTS.md)** - Comprehensive list of functional and non-functional requirements
- 🔧 **[backend/SETUP_GUIDE.md](backend/SETUP_GUIDE.md)** - Detailed backend setup and troubleshooting

---

## ✨ Key Features

### 📌 Three Event Types

| Type | Description | Auto-Scheduled | Example |
|------|-------------|----------------|---------|
| **Fixed** | Time-specific appointments | ❌ | "Team meeting Tuesday 2-3pm" |
| **Recurring** | Repeating habits/tasks | ✅ | "Gym every 2 days, prefer mornings" |
| **Floating** | Flexible tasks with deadlines | ✅ | "Study 3 hours before Friday exam" |

### 🎯 Smart Scheduling

- **Conflict Prevention** - Automatic overlap detection
- **Break Scheduling** - Auto-inserts breaks after long work/meetings (≥45min → 15min break)
- **Sleep & Work Hours** - Respects your schedule preferences
- **Time Rounding** - Clean intervals (5/10/15/30 minutes)
- **Preferred Windows** - Optional time ranges for tasks
- **Priority System** - High/Medium/Low importance

### 📊 Evidence-Based Scoring

- **Health Score** - Schedule sustainability (sleep respect, work-life balance, recovery time)
- **Productivity Score** - Time efficiency (deep work blocks, meeting load, fragmentation)
- **Actionable Insights** - One-click optimizations with before/after preview

### 🔄 Schedule Optimization

5-phase intelligent algorithm that reorganizes your calendar:
1. **Classification** - Sort events by flexibility and importance
2. **Anchor Placement** - Keep fixed/locked events in place
3. **Intelligence Scoring** - Rank by priority, urgency, and preferences
4. **Optimal Slot Finding** - Find best times respecting all constraints
5. **Atomic Update** - Apply all changes in single transaction

### 🧪 Development Tools

- **Test Data Generator** - Create 7/14/30 days of realistic events instantly
- **Clear All Events** - Quick database reset for testing
- **Event History** - Track all schedule changes
- **Search Functionality** - Find events by title, category, or date

### 🎨 Modern UI

- **FullCalendar Integration** - Interactive weekly/monthly views with drag-and-drop
- **Category Icons** - 💼 Work, 👥 Meeting, 👤 Personal, 🎮 Recreational, 🍽️ Meal
- **Visual Indicators** - Color-coded by priority, outlined when locked
- **Context Menus** - Right-click for quick actions
- **Responsive Design** - Clean, professional dark theme interface

---

## 🚀 Quick Start

### Prerequisites
- Python 3.8+
- Node.js 16+
- npm or yarn package manager

### Installation

**Windows (Automated):**
```powershell
# Step 1: Clone and Navigate
cd temporav3

# Step 2: Start Backend
.\setup_backend.bat
# Backend starts on http://localhost:5000

# Step 3: Start Frontend (in new terminal)
.\setup_frontend.bat
# Frontend starts on http://localhost:5173

# Open http://localhost:5173 in your browser
```

**Manual Setup:**

**Backend:**
```powershell
cd backend
pip install -r requirements.txt
python -c "from database import db; db.init_db()"
python app.py
# Running on http://localhost:5000
```

**Frontend:**
```powershell
cd frontend
npm install
npm run dev
# Running on http://localhost:5173
```

**Generate Test Data:**
Once both servers are running, use the "🧪 Test Data Generator" button in the UI to populate your calendar with realistic events.

---

## 💡 Usage Examples

### Create a Fixed Event
```
1. Click "📅 Fixed Event"
2. Title: "Team Meeting"
3. Start: 2026-01-15 14:00
4. End: 2026-01-15 15:00
5. Priority: High, Category: Meeting
6. Submit

→ Event appears immediately on calendar
```

### Create a Recurring Task
```
1. Click "🔄 Recurring Event"
2. Title: "Gym Workout"
3. Duration: 60 minutes
4. Frequency: Every 2 days
5. ☑️ Preferred Time: 09:00 - 11:00
6. Priority: Medium, Category: Recreational
7. Submit

→ Automatically schedules instances for next 30 days
```

### Create a Floating Task
```
1. Click "⏰ Floating Event"
2. Title: "Study for Exam"
3. Duration: 180 minutes
4. Earliest Start: 2026-01-15 08:00
5. Deadline: 2026-01-17 18:00
6. ☑️ Preferred Time: 14:00 - 17:00
7. Priority: High, Category: Work
8. Submit

→ System finds optimal 3-hour slot before deadline
```

### Optimize Your Schedule
```
1. Click "♻️ Optimize Schedule"
2. Select date range (e.g., Monday - Friday)
3. Review proposed changes in preview modal
4. Confirm to apply optimization

→ Events intelligently rearranged for better health & productivity
```

### Generate Test Data
```
1. Click "🧪 Test Data Generator"
2. Choose 7, 14, or 30 days
3. Click "Generate"

→ Creates realistic mix of fixed, floating, and recurring events
```

---

## 🏗️ Technical Stack

### Backend
- **Framework:** Flask 3.x (Python)
- **Database:** SQLite3 with optimized indexes
- **API:** RESTful with CORS support (ports 5173/5174)
- **Port:** 5000

### Frontend
- **Framework:** React 19 with hooks
- **Calendar:** FullCalendar 6.x
- **HTTP:** Axios
- **Build:** Vite 7.x
- **Port:** 5173/5174

### Features
- **8 API endpoints** (events, preferences, scores, statistics, optimization, history, search, dev tools)
- **2 database tables** with foreign keys and indexes
- **3 event types** (fixed, floating, recurring), **5 categories**
- **Real-time validation** on client and server
- **Preview before optimization** with before/after comparison
- **Event history tracking** for all changes
- **Test data generator** for development and demos

---

## 📚 API Documentation

### Core Endpoints

| Endpoint | Method | Purpose |
|----------|--------|---------|
| `/events` | GET, POST, PUT, DELETE | Event CRUD operations |
| `/preferences` | GET, PUT | User schedule preferences |
| `/health-score` | GET | Calculate health score |
| `/productivity-score` | GET | Calculate productivity score |
| `/statistics` | GET | Weekly analytics |
| `/apply-optimization` | POST | Optimize schedule |
| `/history` | GET | View event history |
| `/search` | GET | Search events |
| `/dev/generate-test-data` | POST | Generate test events |
| `/dev/clear-all-events` | POST | Clear all events |

---

## 📚 Documentation

| Document | Description |
|----------|-------------|
| **[ARCHITECTURE.md](ARCHITECTURE.md)** | System design, data flow, component structure |
| **[DATA_FLOW.md](DATA_FLOW.md)** | Complete data flow diagrams and interactions |
| **[REQUIREMENTS.md](REQUIREMENTS.md)** | Functional and non-functional requirements |
| **[backend/SETUP_GUIDE.md](backend/SETUP_GUIDE.md)** | Backend setup and troubleshooting |

---## 🔐 Security & Limitations

### Current Status (Single-User Development)
- ✅ SQL injection protection (parameterized queries)
- ✅ Input validation (client & server)
- ✅ Foreign key constraints
- ⚠️ No authentication (single-user system)
- ⚠️ HTTP only (localhost)

### Known Limitations
1. **Single-User** - No authentication or multi-user support (designed for local use)
2. **30-Day Recurring Window** - Instances generated 30 days ahead
3. **7-Day Optimization Limit** - Maximum range for optimizer
4. **No Undo** - Event changes are permanent (use history for reference)
5. **Local Storage** - SQLite database stored locally

---

## 🚦 Future Enhancements

### Planned Features
- [ ] **Event undo/redo** functionality
- [ ] **Export/Import** calendar data (JSON, iCal)
- [ ] **Dark/Light theme** toggle
- [ ] **Mobile responsive** design improvements
- [ ] **Notification system** for upcoming events
- [ ] **Extended history** with change diffs

### Production Deployment (Future)
- [ ] **User authentication** (JWT/OAuth)
- [ ] **Multi-user support** with team calendars
- [ ] **HTTPS deployment** with SSL
- [ ] **PostgreSQL/MongoDB** for scalability
- [ ] **Cloud hosting** (AWS/Azure/Vercel)

---

## 📈 Version History

### Version 3.0 (January 2026) - Current
- ✅ Test data generator for development
- ✅ Event history tracking
- ✅ Search functionality
- ✅ Drag-and-drop event editing
- ✅ Improved CORS handling
- ✅ Better error handling and logging
- ✅ Updated documentation

### Version 2.0 (November 2025)
- ✅ SQLite database with persistence
- ✅ Streamlined 3 event types
- ✅ Functional optimization with preview
- ✅ Health & Productivity scoring
- ✅ FullCalendar integration
- ✅ User preferences system

### Version 1.0 (October 2025) - Initial Prototype
- ❌ No database (in-memory only)
- ❌ Complex 5 event types
- ❌ Non-functional rescheduling
- ✅ Core concept and basic UI

---

## 📄 License & Usage

© 2026 TEMPORA Project. All Rights Reserved.

This project is a school assignment and is made public for portfolio purposes only.
Copying, distribution, or use of this code is not permitted without explicit permission.

---

## 👏 Acknowledgments

- **FullCalendar** - Interactive calendar component
- **Flask** - Lightweight Python web framework  
- **React** - Modern UI library
- **SQLite** - Reliable embedded database
- **Vite** - Fast frontend build tool

---

<div align="center">

**Made with ❤️ for smarter scheduling**

[Architecture](ARCHITECTURE.md) • [Data Flow](DATA_FLOW.md) • [Requirements](REQUIREMENTS.md)

**Status:** ✅ Production-Ready | **Version:** 3.0 | **Updated:** January 2026

</div>
